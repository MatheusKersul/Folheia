"""Modelos do painel administrativo: fontes de livrarias e moderação."""
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import relationship

from core.database import Base


class BookSource(Base):
    """Fonte externa de preços (Amazon, Mercado Livre, livrarias etc.)."""

    __tablename__ = "book_sources"

    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(120), nullable=False, unique=True, index=True)
    base_url = Column(String(500), nullable=True)
    ativo = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    prioridade = Column(Integer, nullable=False, default=100, server_default="100")
    observacoes = Column(Text, nullable=True)
    criado_em = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    atualizado_em = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "nome": self.nome,
            "base_url": self.base_url,
            "ativo": self.ativo,
            "prioridade": self.prioridade,
            "observacoes": self.observacoes,
        }


class ModerationReport(Base):
    """Denúncia de catálogo/edição criada por um usuário para análise do admin."""

    __tablename__ = "moderation_reports"

    id = Column(Integer, primary_key=True, index=True)
    id_usuario = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    entidade = Column(String(40), nullable=False, default="edition")
    entidade_id = Column(Integer, nullable=False, index=True)
    motivo = Column(String(80), nullable=False)
    descricao = Column(Text, nullable=True)
    status = Column(
        String(20), nullable=False, default="aberto", server_default="aberto", index=True
    )
    decisao = Column(Text, nullable=True)
    resolvido_por = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    criado_em = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    resolvido_em = Column(DateTime(timezone=True), nullable=True)

    autor = relationship("User", foreign_keys=[id_usuario])
    moderador = relationship("User", foreign_keys=[resolvido_por])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "id_usuario": self.id_usuario,
            "entidade": self.entidade,
            "entidade_id": self.entidade_id,
            "motivo": self.motivo,
            "descricao": self.descricao,
            "status": self.status,
            "decisao": self.decisao,
            "resolvido_por": self.resolvido_por,
            "criado_em": self.criado_em.isoformat() if self.criado_em else None,
            "resolvido_em": self.resolvido_em.isoformat() if self.resolvido_em else None,
        }
