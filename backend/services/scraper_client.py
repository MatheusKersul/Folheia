#Responsável por se comunicar com o serviço scraper, que realiza o scraping de ofertas.
import logging
import os
import requests

from services.service_discovery import ServiceDiscovery
from core.errors import classificar_erro, FalhaParada


logger = logging.getLogger(__name__)


def _obter_timeout_scraper():
    bruto = os.getenv("SCRAPER_CONNECT_TIMEOUT", "").strip()
    if not bruto:
        return 120
    try:
        connect_timeout = max(1.0, float(bruto))
        return (connect_timeout, 120)
    except ValueError:
        return 120


class ScraperClient:
    def __init__(self, service_name: str = "scraper-amazon"):
        self.discovery = ServiceDiscovery()
        self.service_name = service_name

    def _enviar_requisicao(self, payload: dict, identificador: str):
        instancias = self.discovery.discover_instances(
            self.service_name
        )

        if not instancias:
            raise FalhaParada(
                f"Nenhuma instância do serviço {self.service_name} "
                "foi encontrada no Cloud Map."
            )

        ultimo_erro = None

        for instancia in instancias:
            ip = instancia.get("Attributes", {}).get(
                "AWS_INSTANCE_IPV4"
            )
            porta = instancia.get("Attributes", {}).get(
                "AWS_INSTANCE_PORT"
            )

            if not ip or not porta:
                logger.warning(
                    "Instância %s não possui IP ou porta válidos. Ignorando.",
                    instancia.get("InstanceId")
                )
                continue

            url = f"http://{ip}:{porta}/scrape"

            logger.info(
                "Tentando serviço %s em %s para %s",
                self.service_name,
                url,
                identificador
            )

            try:
                response = requests.post(
                    url,
                    json=payload,
                    timeout=_obter_timeout_scraper()
                )

                response.raise_for_status()

                resultado = response.json()
                ofertas = resultado.get("ofertas", [])

                logger.info(
                    "Serviço %s retornou %d ofertas para %s",
                    self.service_name,
                    len(ofertas),
                    identificador
                )

                return ofertas

            except requests.RequestException as error:
                ultimo_erro = error

                logger.warning(
                    "Instância %s:%s indisponível: %s",
                    ip,
                    porta,
                    error
                )

        if ultimo_erro is not None:
            raise classificar_erro(ultimo_erro)

        raise FalhaParada(
            f"Nenhuma instância válida do serviço "
            f"{self.service_name} pôde ser contatada."
        ) 

    def executar_scraping(self, isbn: str):
        return self._enviar_requisicao(
            payload={"isbn": isbn},
            identificador=f"ISBN {isbn}"
        )

    def executar_busca_por_titulo(self, titulo: str):
        return self._enviar_requisicao(
            payload={"titulo": titulo},
            identificador=f"título '{titulo}'"
        )