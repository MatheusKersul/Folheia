"""Trilha de auditoria de operações sensíveis (LGPD/GDPR, Slides 11 e 47).

A gravação usa a mesma sessão SQLAlchemy da requisição. O chamador é
responsável por fazer o commit junto com a operação de negócio.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import Request
from sqlalchemy.orm import Session

from models.privacy import AuditLog


def registrar_auditoria(
    db: Session,
    acao: str,
    *,
    usuario_id: Optional[int] = None,
    entidade: Optional[str] = None,
    entidade_id: Optional[Any] = None,
    request: Optional[Request] = None,
    detalhes: Optional[dict] = None,
) -> AuditLog:
    """Adiciona um registro de auditoria à sessão atual."""
    ip = None
    user_agent = None
    request_id = None

    if request is not None:
        ip = request.client.host if request.client else None
        user_agent = (request.headers.get("user-agent") or "")[:255] or None
        request_id = getattr(request.state, "request_id", None)

    registro = AuditLog(
        id_usuario=usuario_id,
        acao=acao[:80],
        entidade=(entidade or "")[:80] or None,
        entidade_id=str(entidade_id) if entidade_id is not None else None,
        ip=ip,
        user_agent=user_agent,
        request_id=request_id,
        detalhes=json.dumps(detalhes, ensure_ascii=False) if detalhes else None,
    )
    db.add(registro)
    return registro
