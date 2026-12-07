"""Modelos de privacidade, consentimento e trilha de auditoria (LGPD/GDPR)."""
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import relationship

from core.database import Base


class Consent(Base):
    """Consentimento do titular para uma finalidade específica."""

    __tablename__ = "consents"
    __table_args__ = (
        UniqueConstraint("id_usuario", "finalidade", name="uq_consent_usuario_finalidade"),
    )

    id = Column(Integer, primary_key=True, index=True)
    id_usuario = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    finalidade = Column(String(80), nullable=False, index=True)
    concedido = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    versao_politica = Column(String(20), nullable=False, default="1.0")
    criado_em = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    atualizado_em = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    revogado_em = Column(DateTime(timezone=True), nullable=True)

    usuario = relationship("User")


class AuditLog(Base):
    """Registro imutável (por convenção da aplicação) de operações sensíveis."""

    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, index=True)
    id_usuario = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    acao = Column(String(80), nullable=False, index=True)
    entidade = Column(String(80), nullable=True, index=True)
    entidade_id = Column(String(80), nullable=True)
    ip = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    request_id = Column(String(80), nullable=True, index=True)
    detalhes = Column(Text, nullable=True)
    criado_em = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    usuario = relationship("User")
