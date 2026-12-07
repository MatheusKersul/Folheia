import asyncio
import logging
from typing import Optional
from fastapi import HTTPException, status
import redis
from sqlalchemy.orm import Session
from core.config import TTL_LIVRO, TTL_NAO_ENCONTRADO
from core.errors import ErroFolheia, FalhaParada, FalhaTemporizacao, FalhaValor
from core.redis_client import (
    redis_client,
    redis_disponivel,
    registrar_falha_redis,
    registrar_sucesso_redis,
)
from crud.crud_book import find_book
from schemas.book import RespostaLivros, OfertaLivro, RespostaBusca
from services.scraper_client import ScraperClient

logger = logging.getLogger("folheia.cache")

async def buscar_livro_com_cache(
    db: Session,
    tipo: Optional[str],
    termo: str,
    cache_client: Optional[redis.Redis] = None,
) -> RespostaLivros:
    """
    Busca um livro com estratégia de cache-aside no Redis:
    1. Verifica cache no Redis.
    2. Se não encontrado no cache, consulta via SQLAlchemy ORM.
    3. Se encontrado no banco, armazena no Redis com TTL de 1 hora.
    4. Se inexistente no banco, armazena marcador negativo ('null') por 60 segundos
       para evitar sobrecarga (cache penetration / dog-piling).
    """
    r_client = cache_client or redis_client
    usar_circuito = cache_client is None

    termo_limpo = (termo or "").strip()
    if not termo_limpo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Campo de busca vazio"
        )

    tipo_limpo = (tipo or "").strip().lower()
    if tipo_limpo not in {"isbn", "titulo", "autor"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de busca inválido: '{tipo}'. Tipos válidos: 'isbn', 'titulo', 'autor'."
        )

    # Monta a chave de cache normalizada
    if tipo_limpo == "isbn":
        termo_formatado = termo_limpo.replace("-", "").strip()
    else:
        termo_formatado = " ".join(termo_limpo.lower().split())
    chave_consulta = f"livro:{tipo_limpo}:{termo_formatado}"

    # 1. Consulta ao cache Redis (com fail-safe se o Redis estiver indisponível)
    cached_value = None
    try:
        if usar_circuito and not redis_disponivel():
            raise ConnectionError("circuito do Redis aberto por indisponibilidade recente")
        cached_value = r_client.get(chave_consulta)
        if usar_circuito:
            registrar_sucesso_redis()
    except Exception as err:
        print(f"[REDIS AVISO] Falha ao ler cache ({chave_consulta}): {err}")
        if usar_circuito:
            registrar_falha_redis()
        cached_value = None

    if cached_value == "null":
        print(f"[REDIS HIT NEGATIVO] Chave '{chave_consulta}' em cache como inexistente.")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Nenhuma obra encontrada para '{termo_limpo}'"
        )
    if cached_value:
        try:
            print(f"[REDIS HIT] Obra recuperada do Redis: {chave_consulta}")
            return RespostaLivros.model_validate_json(cached_value)
        except Exception:
            pass  # Se JSON do cache estiver corrompido, reconsulta banco

    print(f"[REDIS MISS] Chave '{chave_consulta}' nao encontrada no cache. Consultando banco de dados...")

    # 2. Consulta ao banco de dados via ORM
    try:
        livro = find_book(db, tipo=tipo_limpo, termo=termo_limpo)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err)
        )
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erro interno ao consultar o banco de dados: {str(err)}"
        )

    # 3. Trata livro não encontrado
    if not livro:
        try:
            if usar_circuito and not redis_disponivel():
                raise ConnectionError("circuito do Redis aberto")
            r_client.set(chave_consulta, "null", ex=TTL_NAO_ENCONTRADO)
            if usar_circuito:
                registrar_sucesso_redis()
            print(f"[REDIS SET NEGATIVO] Chave '{chave_consulta}' salva como 'null' (TTL {TTL_NAO_ENCONTRADO}s).")
        except Exception as err:
            if usar_circuito:
                registrar_falha_redis()
            print(f"[REDIS AVISO] Falha ao salvar marcador negativo: {err}")

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Nenhuma obra encontrada para '{termo_limpo}'"
        )

    resposta = RespostaLivros.from_edition(livro)

    # 4. Salva no cache com TTL padrão (1 hora)
    try:
        if usar_circuito and not redis_disponivel():
            raise ConnectionError("circuito do Redis aberto")
        r_client.set(chave_consulta, resposta.model_dump_json(), ex=TTL_LIVRO)
        if usar_circuito:
            registrar_sucesso_redis()
        print(f"[REDIS SET] Obra salva no cache com sucesso: '{chave_consulta}' (TTL {TTL_LIVRO}s).")
    except Exception as err:
        if usar_circuito:
            registrar_falha_redis()
        print(f"[REDIS AVISO] Falha ao salvar no cache: {err}")

    return resposta



async def buscar_precos_ofertas(
    tipo: str,
    termo: str
) -> RespostaBusca:
    """
    Busca ofertas na Amazon por ISBN ou título preservando os metadados extraídos.
    """
    tipo_limpo = (tipo or "").strip().lower()
    termo_limpo = (termo or "").strip()

    if tipo_limpo not in ("isbn", "titulo"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de busca inválido. Utilize 'isbn' ou 'titulo'."
        )

    if not termo_limpo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Informe um termo válido para buscar na Amazon."
        )

    scraper = ScraperClient()

    try:
        if tipo_limpo == "isbn":
            resultados = await asyncio.to_thread(
                scraper.executar_scraping,
                termo_limpo
            )
        else:
            resultados = await asyncio.to_thread(
                scraper.executar_busca_por_titulo,
                termo_limpo
            )
    except FalhaValor as erro:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=erro.mensagem,
        )
    except (FalhaParada, FalhaTemporizacao) as erro:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=erro.mensagem,
        )
    except ErroFolheia as erro:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=erro.mensagem,
        )

    ofertas_encontradas = [
        OfertaLivro(
            loja=oferta.get("loja") or "Amazon",
            preco=oferta.get("preco") or 0.0,
            link=oferta.get("link") or "",
            titulo=oferta.get("titulo"),
            autor=oferta.get("autor"),
            disponibilidade=oferta.get("disponibilidade"),
            isbn_13=oferta.get("isbn_13"),
            editora=oferta.get("editora"),
            data_publicacao=oferta.get("data_publicacao"),
            formato=oferta.get("formato"),
            num_paginas=oferta.get("num_paginas"),
            images_url=oferta.get("images_url"),
        )
        for oferta in (resultados or [])
    ]

    return RespostaBusca(
        titulo=termo_limpo if tipo_limpo == "titulo" else None,
        isbn=termo_limpo if tipo_limpo == "isbn" else "Não informado",
        ofertas=ofertas_encontradas
    )
