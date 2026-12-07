from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from core.audit import registrar_auditoria
from core.database import get_db
from core.deps import get_current_user
from models.admin import ModerationReport
from models.user import User
from schemas.admin import DenunciaCreateRequest
from services import admin_service

router = APIRouter(tags=["Moderação"])


@router.post("/denuncias", status_code=status.HTTP_201_CREATED)
def rota_criar_denuncia(
    payload: DenunciaCreateRequest,
    request: Request,
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Permite que um usuário denuncie uma edição do catálogo."""
    denuncia = admin_service.criar_denuncia(db, usuario.id, payload)
    registrar_auditoria(
        db,
        "moderacao.denuncia.criada",
        usuario_id=usuario.id,
        entidade="moderation_report",
        entidade_id=denuncia["id"],
        request=request,
    )
    db.commit()
    return denuncia


@router.get("/denuncias/minhas")
def rota_minhas_denuncias(
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Lista as denúncias abertas pelo próprio usuário."""
    denuncias = (
        db.query(ModerationReport)
        .filter(ModerationReport.id_usuario == usuario.id)
        .order_by(ModerationReport.criado_em.desc())
        .limit(100)
        .all()
    )
    return {"denuncias": [item.to_dict() for item in denuncias]}
