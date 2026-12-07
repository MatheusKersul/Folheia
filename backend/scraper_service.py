import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn

from scrappers.scraper_amazon import executar_scraping_amazon
from scrappers.scraper_amazon_titulo import (
    executar_scraping_amazon_por_titulo,
)
from services.service_discovery import ServiceDiscovery


load_dotenv()


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger("folheia.scraper.amazon")


app = FastAPI(
    title="Folheia - Scraper Amazon",
    description="Serviço de scraping da Amazon por ISBN ou título",
    version="2.0.0",
)


PORT = int(os.getenv("SCRAPER_PORT", "8003"))
SERVICE_ID = os.getenv("CLOUD_MAP_SERVICE_ID")

discovery = ServiceDiscovery()


class ScrapeRequest(BaseModel):
    isbn: str | None = None
    titulo: str | None = None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "scraper-amazon",
    }


@app.post("/scrape")
def scrape(request: ScrapeRequest):

    if request.isbn and request.titulo:
        raise HTTPException(
            status_code=422,
            detail="Informe ISBN ou título, não ambos.",
        )

    if not request.isbn and not request.titulo:
        raise HTTPException(
            status_code=422,
            detail="É necessário informar ISBN ou título.",
        )

    try:
        # Fluxo antigo: busca por ISBN para enriquecimento do catálogo.
        if request.isbn:
            logger.info(
                "Recebida solicitação Amazon por ISBN: %s",
                request.isbn,
            )

            ofertas = executar_scraping_amazon(request.isbn)

            return {
                "isbn": request.isbn,
                "ofertas": ofertas or [],
            }

        # Fluxo novo: busca por título para comparação de preços.
        logger.info(
            "Recebida solicitação Amazon por título: %s",
            request.titulo,
        )

        ofertas = executar_scraping_amazon_por_titulo(
            request.titulo
        )

        return {
            "titulo": request.titulo,
            "ofertas": ofertas,
        }

    except Exception as error:
        logger.exception(
            "Erro no scraping Amazon: %s",
            error,
        )

        raise HTTPException(
            status_code=500,
            detail="Erro ao executar scraping da Amazon.",
        )


if __name__ == "__main__":
    if not SERVICE_ID:
        raise RuntimeError(
            "CLOUD_MAP_SERVICE_ID não está configurado."
        )

    instance_id = discovery.register_instance(
        service_id=SERVICE_ID,
        port=PORT,
    )

    logger.info(
        "Scraper Amazon iniciado na porta %s",
        PORT,
    )

    logger.info(
        "Instância registrada no Cloud Map: %s",
        instance_id,
    )

    try:
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=PORT,
        )

    finally:
        discovery.deregister_instance(
            service_id=SERVICE_ID,
            instance_id=instance_id,
        )

        logger.info(
            "Scraper Amazon encerrado e removido do Cloud Map."
        )