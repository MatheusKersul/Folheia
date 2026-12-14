from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from core.database import get_db_read
from core.deps import get_current_user
from models.user import User
from schemas.book import RespostaBusca, RespostaLivros, RespostaSugestoes
from services.book_service import (
    buscar_livro_com_cache,
    buscar_precos_ofertas,
    sugerir_livros_com_cache,
)

router = APIRouter(tags=["Livros e Preços"])

@router.get("/buscar-livros", response_model=RespostaLivros)
async def rota_buscar_livros(
    tipo: Optional[str] = None,
    termo: str = "",
    db: Session = Depends(get_db_read)
):
    """
    Busca as informações cadastrais de uma obra no catálogo.
    Aceita busca por:
    - 'titulo': Busca textual no título
    - 'autor': Busca textual no nome do autor
    - 'isbn': Busca exata pelo ISBN-13
    Utiliza réplica de leitura da AWS e cache inteligente no Redis.
    """
    return await buscar_livro_com_cache(db=db, tipo=tipo, termo=termo)


@router.get("/sugestoes-livros", response_model=RespostaSugestoes)
async def rota_sugerir_livros(
    tipo: str = "titulo",
    termo: str = "",
    limite: int = Query(8, ge=1, le=15),
    db: Session = Depends(get_db_read),
):
    """
    Retorna sugestões de autocomplete para título, autor ou ISBN a partir
    do catálogo oficial (PostgreSQL pg_trgm + unaccent na réplica de leitura
    com cache curto no Redis).
    """
    return await sugerir_livros_com_cache(
        db=db, tipo=tipo, termo=termo, limite=limite
    )


@router.get("/buscar-precos", response_model=RespostaBusca)
async def rota_buscar_precos(
    tipo: str,
    termo: str,
    usuario: User = Depends(get_current_user),
):
    """
    Consulta ofertas e metadados extraídos pelo scraper da Amazon (requer autenticação).
    """
    return await buscar_precos_ofertas(tipo=tipo, termo=termo)
