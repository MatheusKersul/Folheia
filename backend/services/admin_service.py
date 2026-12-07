"""Serviços do painel administrativo: fontes, moderação e auditoria."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from models.admin import BookSource, ModerationReport
from models.book import Edition
from models.privacy import AuditLog
from schemas.admin import DenunciaCreateRequest, FonteCreateRequest, FonteUpdateRequest

STATUS_MODERACAO = {"aberto", "em_analise", "resolvido", "rejeitado"}


def listar_fontes(db: Session) -> list[dict]:
    fontes = db.query(BookSource).order_by(
        BookSource.prioridade.asc(), BookSource.nome.asc()
    ).all()
    return [fonte.to_dict() for fonte in fontes]


def criar_fonte(db: Session, payload: FonteCreateRequest) -> dict:
    nome = payload.nome.strip()
    if db.query(BookSource).filter(BookSource.nome == nome).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe uma fonte com este nome.",
        )

    fonte = BookSource(
        nome=nome,
        base_url=(payload.base_url or "").strip() or None,
        ativo=payload.ativo,
        prioridade=payload.prioridade,
        observacoes=payload.observacoes,
    )
    db.add(fonte)
    db.commit()
    db.refresh(fonte)
    return fonte.to_dict()


def atualizar_fonte(db: Session, fonte_id: int, payload: FonteUpdateRequest) -> dict:
    fonte = db.get(BookSource, fonte_id)
    if fonte is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fonte não encontrada.",
        )

    if payload.nome is not None:
        nome = payload.nome.strip()
        duplicada = (
            db.query(BookSource)
            .filter(BookSource.nome == nome, BookSource.id != fonte_id)
            .first()
        )
        if duplicada is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Já existe uma fonte com este nome.",
            )
        fonte.nome = nome

    if payload.base_url is not None:
        fonte.base_url = payload.base_url.strip() or None
    if payload.ativo is not None:
        fonte.ativo = payload.ativo
    if payload.prioridade is not None:
        fonte.prioridade = payload.prioridade
    if payload.observacoes is not None:
        fonte.observacoes = payload.observacoes

    db.commit()
    db.refresh(fonte)
    return fonte.to_dict()


def remover_fonte(db: Session, fonte_id: int) -> None:
    fonte = db.get(BookSource, fonte_id)
    if fonte is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fonte não encontrada.",
        )
    db.delete(fonte)
    db.commit()


def criar_denuncia(
    db: Session, usuario_id: int, payload: DenunciaCreateRequest
) -> dict:
    if payload.entidade == "edition":
        if db.get(Edition, payload.entidade_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Edição não encontrada.",
            )

    denuncia = ModerationReport(
        id_usuario=usuario_id,
        entidade=payload.entidade,
        entidade_id=payload.entidade_id,
        motivo=payload.motivo.strip(),
        descricao=payload.descricao,
        status="aberto",
    )
    db.add(denuncia)
    db.commit()
    db.refresh(denuncia)
    return denuncia.to_dict()


def listar_denuncias(db: Session, status_filtro: str | None = None) -> list[dict]:
    query = db.query(ModerationReport)
    if status_filtro:
        query = query.filter(ModerationReport.status == status_filtro)
    denuncias = query.order_by(ModerationReport.criado_em.desc()).limit(200).all()
    return [denuncia.to_dict() for denuncia in denuncias]


def resolver_denuncia(
    db: Session,
    denuncia_id: int,
    novo_status: str,
    decisao: str | None,
    moderador_id: int,
) -> dict:
    if novo_status not in STATUS_MODERACAO:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Status de moderação inválido.",
        )

    denuncia = db.get(ModerationReport, denuncia_id)
    if denuncia is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Denúncia não encontrada.",
        )

    denuncia.status = novo_status
    denuncia.decisao = decisao
    denuncia.resolvido_por = moderador_id
    denuncia.resolvido_em = (
        datetime.now(timezone.utc)
        if novo_status in ("resolvido", "rejeitado")
        else None
    )

    db.commit()
    db.refresh(denuncia)
    return denuncia.to_dict()


def listar_auditoria(db: Session, limite: int = 100, acao: str | None = None) -> list[dict]:
    query = db.query(AuditLog)
    if acao:
        query = query.filter(AuditLog.acao == acao)
    registros = query.order_by(AuditLog.criado_em.desc()).limit(min(limite, 500)).all()
    return [
        {
            "id": registro.id,
            "id_usuario": registro.id_usuario,
            "acao": registro.acao,
            "entidade": registro.entidade,
            "entidade_id": registro.entidade_id,
            "ip": registro.ip,
            "request_id": registro.request_id,
            "detalhes": registro.detalhes,
            "criado_em": registro.criado_em.isoformat() if registro.criado_em else None,
        }
        for registro in registros
    ]
