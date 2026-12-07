# Serviço de scraping do Mercado Livre
import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn

from scrappers.scraper_mercadolivre import (
    executar_scraping_mercado_livre_por_titulo,
)
from services.service_discovery import ServiceDiscovery


load_dotenv()


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger("folheia.scraper.mercadolivre")


app = FastAPI(
    title="Folheia - Scraper Mercado Livre",
    description="Serviço de scraping do Mercado Livre por título",
    version="1.0.0",
)


PORT = int(os.getenv("MERCADO_LIVRE_SCRAPER_PORT", "8004"))
SERVICE_ID = os.getenv("CLOUD_MAP_MERCADO_LIVRE_SERVICE_ID")

discovery = ServiceDiscovery()


class ScrapeRequest(BaseModel):
    titulo: str


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "scraper-mercadolivre",
    }


@app.post("/scrape")
def scrape(request: ScrapeRequest):

    if not request.titulo.strip():
        raise HTTPException(
            status_code=422,
            detail="É necessário informar um título.",
        )

    try:
        logger.info(
            "Recebida solicitação Mercado Livre por título: %s",
            request.titulo,
        )

        ofertas = executar_scraping_mercado_livre_por_titulo(
            request.titulo
        )

        return {
            "titulo": request.titulo,
            "ofertas": ofertas or [],
        }

    except Exception as error:
        logger.exception(
            "Erro no scraping Mercado Livre: %s",
            error,
        )

        raise HTTPException(
            status_code=500,
            detail="Erro ao executar scraping do Mercado Livre.",
        )


if __name__ == "__main__":
    if not SERVICE_ID:
        raise RuntimeError(
            "CLOUD_MAP_MERCADO_LIVRE_SERVICE_ID não está configurado."
        )

    instance_id = discovery.register_instance(
        service_id=SERVICE_ID,
        port=PORT,
    )

    logger.info(
        "Scraper Mercado Livre iniciado na porta %s",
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
            "Scraper Mercado Livre encerrado e removido do Cloud Map."
        )