"""Serviços de privacidade: perfil, consentimentos, exportação e exclusão."""
from __future__ import annotations

import csv
import io
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from core.config import EMAIL_REGEX
from core.security import gerar_hash_senha, verificar_senha
from models.privacy import Consent
from models.user import User
from schemas.profile import AtualizarPerfilRequest

CONSENTIMENTOS_PADRAO = {
    "privacidade": True,
    "alertas_preco": False,
    "comunicacoes_marketing": False,
}


def _iso(valor) -> Optional[str]:
    return valor.isoformat() if valor else None


def _garantir_consentimentos(db: Session, usuario_id: int) -> list[Consent]:
    existentes = (
        db.query(Consent).filter(Consent.id_usuario == usuario_id).all()
    )
    mapa = {item.finalidade: item for item in existentes}
    criados = False

    for finalidade, concedido in CONSENTIMENTOS_PADRAO.items():
        if finalidade not in mapa:
            mapa[finalidade] = Consent(
                id_usuario=usuario_id,
                finalidade=finalidade,
                concedido=concedido,
                versao_politica="1.0",
            )
            db.add(mapa[finalidade])
            criados = True

    if criados:
        db.commit()

    return sorted(mapa.values(), key=lambda item: item.finalidade)


def obter_perfil(db: Session, usuario: User) -> dict:
    consentimentos = _garantir_consentimentos(db, usuario.id)
    return {
        "id": usuario.id,
        "nome": usuario.nome,
        "email": usuario.email,
        "permissoes": usuario.permissoes,
        "email_verificado": bool(usuario.email_verified),
        "mfa_habilitado": bool(usuario.mfa_enabled),
        "criado_em": _iso(usuario.created_at),
        "consentimentos": [
            {
                "finalidade": item.finalidade,
                "concedido": bool(item.concedido),
                "versao_politica": item.versao_politica,
                "atualizado_em": _iso(item.atualizado_em or item.criado_em),
            }
            for item in consentimentos
        ],
    }


def atualizar_perfil(
    db: Session, usuario: User, payload: AtualizarPerfilRequest
) -> dict:
    alterou = False

    if payload.nome is not None:
        nome = payload.nome.strip()
        if not nome:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="O nome não pode ficar vazio.",
            )
        usuario.nome = nome
        alterou = True

    if payload.email is not None:
        email = payload.email.strip().lower()
        if not EMAIL_REGEX.match(email):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Formato de e-mail inválido.",
            )
        duplicado = (
            db.query(User)
            .filter(User.email == email, User.id != usuario.id)
            .first()
        )
        if duplicado is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="E-mail já cadastrado por outro usuário.",
            )
        if email != usuario.email:
            usuario.email = email
            # Trocar o e-mail exige nova confirmação em ambientes que a exigem.
            usuario.email_verified = False
            alterou = True

    if alterou:
        db.commit()
        db.refresh(usuario)

    return obter_perfil(db, usuario)


def atualizar_consentimentos(
    db: Session, usuario: User, consentimentos: dict[str, bool]
) -> list[dict]:
    atuais = {item.finalidade: item for item in _garantir_consentimentos(db, usuario.id)}
    agora = datetime.now(timezone.utc)

    for finalidade, concedido in consentimentos.items():
        finalidade = (finalidade or "").strip()
        if not finalidade:
            continue
        item = atuais.get(finalidade)
        if item is None:
            item = Consent(
                id_usuario=usuario.id,
                finalidade=finalidade[:80],
                concedido=bool(concedido),
                versao_politica="1.0",
            )
            db.add(item)
            atuais[finalidade] = item
        else:
            item.concedido = bool(concedido)
            item.revogado_em = None if concedido else agora

    db.commit()
    return obter_perfil(db, usuario)["consentimentos"]


def exportar_dados(db: Session, usuario: User) -> dict:
    """Monta a exportação completa dos dados pessoais do titular."""
    perfil = obter_perfil(db, usuario)

    bibliotecas = []
    for biblioteca in usuario.libraries:
        itens = []
        for link in biblioteca.links:
            edicao = link.livro
            itens.append(
                {
                    "item_id": link.id,
                    "edition_id": edicao.id if edicao else None,
                    "titulo": edicao.titulo if edicao else None,
                    "autor": edicao.autor if edicao else None,
                    "isbn": edicao.isbn_13 if edicao else None,
                    "verificada": bool(edicao.verificada) if edicao else None,
                    "adicionado_em": _iso(link.criado_em),
                }
            )
        bibliotecas.append(
            {
                "id": biblioteca.id,
                "nome": biblioteca.nome,
                "itens": itens,
            }
        )

    edicoes_proprias = [
        {
            "id": edicao.id,
            "titulo": edicao.titulo,
            "autor": edicao.autor,
            "isbn": edicao.isbn_13,
            "editora": edicao.editora,
            "verificada": bool(edicao.verificada),
        }
        for edicao in usuario.edicoes_criadas
    ]

    return {
        "exportado_em": datetime.now(timezone.utc).isoformat(),
        "perfil": perfil,
        "bibliotecas": bibliotecas,
        "edicoes_proprias": edicoes_proprias,
    }


def exportar_dados_csv(db: Session, usuario: User) -> str:
    """Gera um CSV simples e legível com os dados pessoais do titular."""
    dados = exportar_dados(db, usuario)
    buffer = io.StringIO()
    escritor = csv.writer(buffer)
    escritor.writerow(["secao", "campo", "valor"])

    for campo, valor in dados["perfil"].items():
        if campo == "consentimentos":
            for consentimento in valor:
                escritor.writerow(
                    [
                        "consentimento",
                        consentimento["finalidade"],
                        str(consentimento["concedido"]),
                    ]
                )
            continue
        escritor.writerow(["perfil", campo, valor])

    for biblioteca in dados["bibliotecas"]:
        for item in biblioteca["itens"]:
            escritor.writerow(
                [
                    "biblioteca",
                    f"{item['titulo']} (edition_id={item['edition_id']})",
                    item["autor"],
                ]
            )

    for edicao in dados["edicoes_proprias"]:
        escritor.writerow(["edicao_propria", edicao["titulo"], edicao["autor"]])

    return buffer.getvalue()


def excluir_conta(
    db: Session, usuario: User, senha: str, confirmacao: str
) -> dict:
    """
    Exclusão com anonimização (soft delete): o registro é preservado apenas
    para integridade referencial/auditoria, sem dados pessoais identificáveis.
    """
    if (confirmacao or "").strip().upper() != "EXCLUIR":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Digite EXCLUIR para confirmar a remoção da conta.",
        )

    if not verificar_senha(senha, usuario.senha):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Senha incorreta. A conta não foi excluída.",
        )

    agora = datetime.now(timezone.utc)

    # Remove dados pessoais derivados antes de anonimizar o titular.
    for biblioteca in list(usuario.libraries):
        db.delete(biblioteca)
    for edicao in list(usuario.edicoes_criadas):
        db.delete(edicao)

    for consentimento in db.query(Consent).filter(
        Consent.id_usuario == usuario.id
    ):
        consentimento.concedido = False
        consentimento.revogado_em = agora

    usuario.nome = "Usuário excluído"
    usuario.email = f"excluido+{usuario.id}@anonimo.local"
    usuario.senha = gerar_hash_senha(secrets.token_urlsafe(32))
    usuario.email_verified = False
    usuario.mfa_enabled = False
    usuario.totp_secret = None
    usuario.status = "deleted"
    usuario.deleted_at = agora

    db.commit()
    return {
        "mensagem": "Conta excluída e dados pessoais anonimizados.",
        "anonimizado": True,
        "deleted_at": agora.isoformat(),
    }
