import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import requests

from core.errors import FalhaParada
from services.scraper_client import ScraperClient


class TestScraperClient(unittest.TestCase):

    def setUp(self):
        self.discovery_patcher = patch(
            "services.scraper_client.ServiceDiscovery"
        )
        self.mock_discovery_class = self.discovery_patcher.start()

        self.mock_discovery = (
            self.mock_discovery_class.return_value
        )

        self.client = ScraperClient()

    def tearDown(self):
        self.discovery_patcher.stop()

    def criar_instancia(self, ip="172.28.0.2", porta="8003"):
        return {
            "InstanceId": "instancia-teste",
            "Attributes": {
                "AWS_INSTANCE_IPV4": ip,
                "AWS_INSTANCE_PORT": porta
            }
        }

    def criar_resposta(self, ofertas):
        response = Mock()
        response.json.return_value = {
            "ofertas": ofertas
        }
        response.raise_for_status.return_value = None

        return response

    @patch("services.scraper_client.requests.post")
    def test_busca_por_titulo_com_sucesso(self, mock_post):

        ofertas_esperadas = [
            {
                "loja": "Amazon",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro"
            }
        ]

        self.mock_discovery.discover_instances.return_value = [
            self.criar_instancia()
        ]

        mock_post.return_value = self.criar_resposta(
            ofertas_esperadas
        )

        resultado = self.client.executar_busca_por_titulo(
            "Dom Casmurro"
        )

        self.assertEqual(resultado, ofertas_esperadas)

        mock_post.assert_called_once_with(
            "http://172.28.0.2:8003/scrape",
            json={"titulo": "Dom Casmurro"},
            timeout=120
        )

    def test_falha_quando_nao_existirem_instancias(self):

        self.mock_discovery.discover_instances.return_value = []

        with self.assertRaises(FalhaParada):
            self.client.executar_busca_por_titulo(
                "Dom Casmurro"
            )

    @patch("services.scraper_client.requests.post")
    def test_falha_quando_instancia_estiver_indisponivel(
        self,
        mock_post
    ):

        self.mock_discovery.discover_instances.return_value = [
            self.criar_instancia()
        ]

        mock_post.side_effect = requests.ConnectionError(
            "Serviço indisponível"
        )

        with self.assertRaises(Exception):
            self.client.executar_busca_por_titulo(
                "Dom Casmurro"
            )

        mock_post.assert_called_once()

    @patch("services.scraper_client.requests.post")
    def test_tenta_outra_instancia_quando_a_primeira_falha(
        self,
        mock_post
    ):

        ofertas_esperadas = [
            {
                "loja": "Amazon",
                "preco": 49.90,
                "link": "https://amazon.com.br/livro"
            }
        ]

        self.mock_discovery.discover_instances.return_value = [
            self.criar_instancia("172.28.0.2", "8003"),
            self.criar_instancia("172.28.0.3", "8003")
        ]

        mock_post.side_effect = [
            requests.ConnectionError(
                "Primeira instância indisponível"
            ),
            self.criar_resposta(ofertas_esperadas)
        ]

        resultado = self.client.executar_busca_por_titulo(
            "Dom Casmurro"
        )

        self.assertEqual(resultado, ofertas_esperadas)

        self.assertEqual(mock_post.call_count, 2)

        self.assertEqual(
            mock_post.call_args_list[0].args[0],
            "http://172.28.0.2:8003/scrape"
        )

        self.assertEqual(
            mock_post.call_args_list[1].args[0],
            "http://172.28.0.3:8003/scrape"
        )


if __name__ == "__main__":
    unittest.main()
