from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from core.audit import registrar_auditoria
from core.database import get_db
from core.deps import get_current_user
from models.user import User
from schemas.profile import (
    AtualizarConsentimentosRequest,
    AtualizarPerfilRequest,
    ExclusaoContaRequest,
)
from services import privacy_service

router = APIRouter(prefix="/perfil", tags=["Perfil e Privacidade"])


@router.get("")
def rota_obter_perfil(
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Dados do próprio titular, incluindo consentimentos."""
    return privacy_service.obter_perfil(db, usuario)


@router.patch("")
def rota_atualizar_perfil(
    payload: AtualizarPerfilRequest,
    request: Request,
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Atualiza nome/e-mail do próprio titular."""
    perfil = privacy_service.atualizar_perfil(db, usuario, payload)
    registrar_auditoria(
        db,
        "perfil.atualizado",
        usuario_id=usuario.id,
        request=request,
        detalhes={"campos": list(payload.model_dump(exclude_none=True).keys())},
    )
    db.commit()
    return perfil


@router.get("/consentimentos")
def rota_listar_consentimentos(
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Lista as finalidades e o estado atual de consentimento."""
    return {"consentimentos": privacy_service.obter_perfil(db, usuario)["consentimentos"]}


@router.put("/consentimentos")
def rota_atualizar_consentimentos(
    payload: AtualizarConsentimentosRequest,
    request: Request,
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Concede ou revoga consentimentos a qualquer momento."""
    consentimentos = privacy_service.atualizar_consentimentos(
        db, usuario, payload.consentimentos
    )
    registrar_auditoria(
        db,
        "perfil.consentimentos.atualizados",
        usuario_id=usuario.id,
        request=request,
        detalhes={"finalidades": payload.consentimentos},
    )
    db.commit()
    return {"consentimentos": consentimentos}


@router.get("/exportar")
def rota_exportar_dados(
    request: Request,
    formato: str = Query("json", pattern="^(json|csv)$"),
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Exporta todos os dados pessoais do titular em JSON ou CSV."""
    registrar_auditoria(
        db,
        "perfil.dados.exportados",
        usuario_id=usuario.id,
        request=request,
        detalhes={"formato": formato},
    )
    db.commit()

    if formato == "csv":
        conteudo = privacy_service.exportar_dados_csv(db, usuario)
        return Response(
            content=conteudo,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="folheia-meus-dados.csv"'
            },
        )

    return privacy_service.exportar_dados(db, usuario)


@router.delete("")
def rota_excluir_conta(
    payload: ExclusaoContaRequest,
    request: Request,
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Exclusão com anonimização (soft delete) e remoção dos dados derivados.
    """
    resultado = privacy_service.excluir_conta(
        db, usuario, senha=payload.senha, confirmacao=payload.confirmacao
    )
    registrar_auditoria(
        db,
        "perfil.conta.excluida",
        usuario_id=usuario.id,
        request=request,
    )
    db.commit()
    return resultado
