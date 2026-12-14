# Scraper Amazon por título
import logging
import os
import time

import requests
from dotenv import load_dotenv

try:
    from scrappers.filtro_titulo import filtrar_ofertas_por_titulo
except ImportError:
    from filtro_titulo import filtrar_ofertas_por_titulo


load_dotenv()

logger = logging.getLogger("folheia.scraper.amazon")

API_KEY = os.getenv("BRIGHTDATA_API_KEY")
COLLECTOR_ID = os.getenv("BRIGHTDATA_AMAZON_COLLECTOR_ID")

BASE_URL = "https://api.brightdata.com"

HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
}

INTERVALO_POLLING = 2
TIMEOUT_COLETA = 180


def executar_scraper(titulo: str) -> list[dict]:

    if not COLLECTOR_ID:
        raise RuntimeError(
            "BRIGHTDATA_AMAZON_COLLECTOR_ID não configurado."
        )

    if not API_KEY:
        raise RuntimeError("BRIGHTDATA_API_KEY não configurada.")

    if not titulo or not titulo.strip():
        raise ValueError("O título do livro não foi informado.")

    inicio = time.perf_counter()

    resposta = requests.post(
        f"{BASE_URL}/dca/trigger",
            params={
        "collector": COLLECTOR_ID,
    },
    headers=HEADERS,
    json=[{"book_title": titulo.strip()}],
    timeout=60,
    )

    if not resposta.ok:
        raise RuntimeError(
            f"Erro Bright Data ({resposta.status_code}): "
            f"{resposta.text}"
        )

    collection_id = resposta.json().get("collection_id")

    if not collection_id:
        raise RuntimeError(
            "Bright Data não retornou um collection_id."
        )

    logger.info(
        "Coleta Amazon iniciada. ID: %s",
        collection_id,
    )

    while time.perf_counter() - inicio < TIMEOUT_COLETA:

        resultado = requests.get(
            f"{BASE_URL}/dca/dataset",
            params={
                "id": collection_id,
                "format": "json",
            },
            headers=HEADERS,
            timeout=60,
        )

        if resultado.status_code == 202:
            time.sleep(INTERVALO_POLLING)
            continue

        resultado.raise_for_status()

        dados = resultado.json()

        if isinstance(dados, dict):
            dados = [dados]

        if not isinstance(dados, list):
            raise RuntimeError(
                "Formato inesperado na resposta da Bright Data."
            )

        logger.info(
            "Coleta Amazon concluída em %.2fs. Produtos: %s",
            time.perf_counter() - inicio,
            len(dados),
        )

        return dados

    raise TimeoutError(
        f"A coleta Amazon excedeu {TIMEOUT_COLETA} segundos. "
        f"Collection ID: {collection_id}"
    )

def normalizar_resultado_amazon(produto: dict) -> dict | None:

    preco = produto.get("current_price")

    if isinstance(preco, dict):
        valor = preco.get("value")
        moeda = preco.get("currency") or "BRL"
    else:
        valor = preco
        moeda = "BRL"

    try:
        preco_float = float(valor)
    except (TypeError, ValueError):
        logger.warning(
            "Produto descartado por não possuir preço válido: %s",
            produto.get("title"),
        )
        return None

    if preco_float <= 0 or moeda != "BRL":
        logger.warning(
            "Produto descartado por preço inválido ou moeda não suportada: %s",
            produto.get("title"),
        )
        return None

    return {
        "loja": "Amazon",
        "titulo": produto.get("title") or "Título não informado",
        "autor": produto.get("author"),
        "preco": preco_float,
        "link": produto.get("product_page_url") or "",
        "images_url": produto.get("image_url"),
        "editora": produto.get("publisher"),
        "disponibilidade": "Não informada",
    }

def executar_scraping_amazon_por_titulo(titulo: str) -> list[dict]:
    """
    Executa a busca por título e devolve ofertas normalizadas.
    """

    produtos = executar_scraper(titulo)

    ofertas = []

    for produto in produtos:
        if not isinstance(produto, dict):
            continue

        oferta = normalizar_resultado_amazon(produto)

        if oferta:
            ofertas.append(oferta)

    return filtrar_ofertas_por_titulo(ofertas, titulo)