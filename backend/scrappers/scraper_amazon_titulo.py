# Scraper Amazon por título
import logging
import os
import time

import requests
from dotenv import load_dotenv


load_dotenv()

logger = logging.getLogger("folheia.scraper.amazon")

API_KEY = os.getenv("BRIGHTDATA_API_KEY")
COLLECTOR_ID = "c_mx3dt4amg1sty61wa"

BASE_URL = "https://api.brightdata.com"

HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
}

INTERVALO_POLLING = 2
TIMEOUT_COLETA = 180


def executar_scraper(titulo: str) -> list[dict]:
    """
    Pesquisa um livro pelo título na Amazon usando Bright Data.

    Retorna os produtos encontrados após a conclusão da coleta.
    """

    if not API_KEY:
        raise RuntimeError("BRIGHTDATA_API_KEY não configurada.")

    if not titulo or not titulo.strip():
        raise ValueError("O título do livro não foi informado.")

    inicio = time.perf_counter()

    # 1. Inicia a coleta
    resposta = requests.post(
        f"{BASE_URL}/dca/trigger",
        params={"collector": COLLECTOR_ID},
        headers=HEADERS,
        json=[{"book_title": titulo.strip()}],
        timeout=60,
    )

    resposta.raise_for_status()

    collection_id = resposta.json().get("collection_id")

    if not collection_id:
        raise RuntimeError(
            "Bright Data não retornou um collection_id."
        )

    logger.info(
        "Coleta Amazon iniciada. ID: %s",
        collection_id,
    )

    # 2. Aguarda a conclusão da coleta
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
    """
    Converte um produto da Amazon para o formato comum do Folheia.
    Descarta produtos sem preço válido em BRL.
    """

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

    return ofertas