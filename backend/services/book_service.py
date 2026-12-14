import asyncio
import logging
import math
from urllib.parse import urlsplit, urlunsplit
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
from crud.crud_book import find_book, sugerir_livros
from schemas.book import (
    OfertaLivro,
    RespostaBusca,
    RespostaLivros,
    RespostaSugestoes,
    SugestaoLivro,
)
from scrappers.filtro_titulo import normalizar_texto, titulo_compativel
from services.scraper_client import ScraperClient

logger = logging.getLogger("folheia.cache")
TTL_SUGESTOES = 300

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


async def sugerir_livros_com_cache(
    db: Session,
    tipo: str,
    termo: str,
    limite: int = 8,
    cache_client: Optional[redis.Redis] = None,
) -> RespostaSugestoes:
    """
    Retorna sugestões de autocomplete com cache curto no Redis (TTL 5 min)
    e consulta na réplica de leitura usando pg_trgm + unaccent.
    """
    r_client = cache_client or redis_client
    usar_circuito = cache_client is None

    tipo_limpo = (tipo or "titulo").strip().lower()
    if tipo_limpo not in {"isbn", "titulo", "autor"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de busca inválido: '{tipo}'. Tipos válidos: 'isbn', 'titulo', 'autor'.",
        )

    termo_limpo = (termo or "").strip()
    limite_efetivo = max(1, min(int(limite), 15))

    if tipo_limpo == "isbn":
        termo_chave = termo_limpo.replace("-", "").replace(" ", "")
        minimo = 3
    else:
        termo_chave = normalizar_texto(termo_limpo)
        minimo = 2

    if len(termo_chave) < minimo:
        return RespostaSugestoes(tipo=tipo_limpo, termo=termo_limpo, sugestoes=[])

    chave_cache = f"sugestoes:{tipo_limpo}:{termo_chave}:{limite_efetivo}"

    cached_value = None
    try:
        if usar_circuito and not redis_disponivel():
            raise ConnectionError("circuito do Redis aberto")
        cached_value = r_client.get(chave_cache)
        if usar_circuito:
            registrar_sucesso_redis()
    except Exception as err:
        logger.debug("Cache de sugestões indisponível (%s): %s", chave_cache, err)
        if usar_circuito:
            registrar_falha_redis()
        cached_value = None

    if cached_value:
        try:
            return RespostaSugestoes.model_validate_json(cached_value)
        except Exception:
            pass

    try:
        itens = sugerir_livros(
            db=db,
            tipo=tipo_limpo,
            termo=termo_limpo,
            limite=limite_efetivo,
        )
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(err),
        )
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Erro interno ao buscar sugestões: {str(err)}",
        )

    resposta = RespostaSugestoes(
        tipo=tipo_limpo,
        termo=termo_limpo,
        sugestoes=[SugestaoLivro(**item) for item in itens],
    )

    try:
        if usar_circuito and not redis_disponivel():
            raise ConnectionError("circuito do Redis aberto")
        r_client.set(chave_cache, resposta.model_dump_json(), ex=TTL_SUGESTOES)
        if usar_circuito:
            registrar_sucesso_redis()
    except Exception as err:
        if usar_circuito:
            registrar_falha_redis()
        logger.debug("Falha ao salvar sugestões no cache (%s): %s", chave_cache, err)

    return resposta


def _normalizar_url_oferta(url: str) -> str | None:
    """Normaliza a URL para identificar ofertas duplicadas."""

    if not isinstance(url, str) or not url.strip():
        return None

    try:
        partes = urlsplit(url.strip())

        if (
            partes.scheme.lower() not in ("http", "https")
            or not partes.netloc
            or not partes.hostname
        ):
            return None

        return urlunsplit((
            partes.scheme.lower(),
            partes.netloc.lower(),
            partes.path.rstrip("/") or "/",
            partes.query,
            ""
        ))

    except (ValueError, AttributeError):
        return None


def _preparar_ofertas(
    resultados: list,
    termo_busca: str | None = None,
) -> list[OfertaLivro]:
    """
    Valida, filtra por similaridade de título (quando informado),
    remove duplicatas por URL e ordena as ofertas pelo preço.
    """

    ofertas_validas = []
    urls_processadas = set()

    for resultado in resultados:
        if not isinstance(resultado, dict):
            continue

        loja = resultado.get("loja")
        link = resultado.get("link")
        preco = resultado.get("preco")

        if not isinstance(loja, str) or not loja.strip():
            logger.warning("Oferta descartada: loja não informada.")
            continue

        url_normalizada = _normalizar_url_oferta(link)

        if url_normalizada is None:
            logger.warning(
                "Oferta descartada por URL inválida: %s",
                link
            )
            continue

        if isinstance(preco, bool):
            continue

        try:
            preco_float = float(preco)
        except (TypeError, ValueError, OverflowError):
            logger.warning(
                "Oferta descartada por preço inválido: %s",
                preco
            )
            continue

        if not math.isfinite(preco_float) or preco_float <= 0:
            logger.warning(
                "Oferta descartada por preço inválido: %s",
                preco
            )
            continue

        if url_normalizada in urls_processadas:
            logger.info(
                "Oferta duplicada descartada: %s",
                link
            )
            continue

        titulo_oferta = resultado.get("titulo")
        if termo_busca and not titulo_compativel(termo_busca, titulo_oferta):
            logger.info(
                "Oferta descartada por título não compatível com '%s': %s (%s)",
                termo_busca,
                titulo_oferta,
                loja,
            )
            continue

        urls_processadas.add(url_normalizada)

        imagem_bruta = resultado.get("images_url")
        images_url = None
        if isinstance(imagem_bruta, str):
            images_url = imagem_bruta.strip() or None
        elif isinstance(imagem_bruta, list):
            images_url = next(
                (item.strip() for item in imagem_bruta if isinstance(item, str) and item.strip()),
                None,
            )

        ofertas_validas.append(
            OfertaLivro(
                loja=loja.strip(),
                preco=preco_float,
                link=link.strip(),
                titulo=resultado.get("titulo"),
                autor=resultado.get("autor"),
                disponibilidade=resultado.get("disponibilidade"),
                isbn_13=resultado.get("isbn_13"),
                editora=resultado.get("editora"),
                data_publicacao=resultado.get("data_publicacao"),
                formato=resultado.get("formato"),
                num_paginas=resultado.get("num_paginas"),
                images_url=images_url,
            )
        )

    ofertas_validas.sort(key=lambda oferta: oferta.preco)

    return ofertas_validas


async def buscar_precos_ofertas(
    tipo: str,
    termo: str
) -> RespostaBusca:
    """
    Busca ofertas na Amazon e no Mercado Livre por título.
    Para ISBN, consulta somente a Amazon.

    Os resultados são validados, deduplicados e ordenados
    pelo menor preço antes de serem entregues ao frontend.
    """

    tipo = (tipo or "").strip().lower()
    termo = (termo or "").strip()

    if tipo not in ("isbn", "titulo"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de busca inválido. Utilize 'isbn' ou 'titulo'."
        )

    if not termo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O termo de busca não pode ser vazio."
        )

    scraper_amazon = ScraperClient()

    if tipo == "isbn":
        try:
            resultados = await asyncio.to_thread(
                scraper_amazon.executar_scraping,
                termo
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

    else:
        scraper_mercadolivre = ScraperClient(
            service_name="scraper-mercadolivre"
        )

        resultados_por_loja = await asyncio.gather(
            asyncio.to_thread(
                scraper_amazon.executar_busca_por_titulo,
                termo
            ),
            asyncio.to_thread(
                scraper_mercadolivre.executar_busca_por_titulo,
                termo
            ),
            return_exceptions=True
        )

        resultados = []

        for loja, resultado in zip(
            ("Amazon", "Mercado Livre"),
            resultados_por_loja
        ):
            if isinstance(resultado, Exception):
                logger.warning(
                    "Falha na busca por título na %s: %s",
                    loja,
                    resultado
                )
                continue

            if not isinstance(resultado, list):
                logger.warning(
                    "A busca na %s retornou um formato inesperado.",
                    loja
                )
                continue

            resultados.extend(resultado)

        if all(
            isinstance(resultado, Exception)
            or not isinstance(resultado, list)
            for resultado in resultados_por_loja
        ):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Não foi possível consultar nenhuma loja."
            )

    ofertas_encontradas = _preparar_ofertas(
        resultados,
        termo_busca=termo if tipo == "titulo" else None,
    )

    return RespostaBusca(
        titulo=termo if tipo == "titulo" else None,
        isbn=termo if tipo == "isbn" else "Não informado",
        ofertas=ofertas_encontradas
    )
