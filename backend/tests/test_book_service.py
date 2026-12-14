import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi import HTTPException

from services.book_service import (
    buscar_precos_ofertas,
    _preparar_ofertas,
)


class TestBuscarPrecosOfertas(unittest.IsolatedAsyncioTestCase):

    async def test_busca_titulo_nas_duas_lojas(self):
        amazon = Mock()
        mercado_livre = Mock()

        amazon.executar_busca_por_titulo.return_value = [
            {
                "loja": "Amazon",
                "titulo": "Alice Através do Espelho - Edição Especial",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro"
            }
        ]

        mercado_livre.executar_busca_por_titulo.return_value = [
            {
                "loja": "Mercado Livre",
                "titulo": "Livro Alice Através do Espelho Capa Dura",
                "preco": 35.90,
                "link": "https://mercadolivre.com.br/livro"
            }
        ]

        with patch(
            "services.book_service.ScraperClient",
            side_effect=[amazon, mercado_livre]
        ) as client_class:

            resposta = await buscar_precos_ofertas(
                "titulo",
                "Alice Através do Espelho"
            )

        self.assertEqual(len(resposta.ofertas), 2)
        self.assertEqual(
            {oferta.loja for oferta in resposta.ofertas},
            {"Amazon", "Mercado Livre"}
        )
        self.assertEqual(client_class.call_count, 2)

    async def test_busca_titulo_descarta_patrocinados_e_irrelevantes(self):
        amazon = Mock()
        mercado_livre = Mock()

        amazon.executar_busca_por_titulo.return_value = [
            {
                "loja": "Amazon",
                "titulo": "Dom Casmurro - Machado de Assis",
                "preco": 39.90,
                "link": "https://amazon.com.br/dom-casmurro"
            },
            {
                "loja": "Amazon",
                "titulo": "Kindle 11ª Geração - Mais leve e compacto",
                "preco": 499.00,
                "link": "https://amazon.com.br/kindle-patrocinado"
            },
            {
                "loja": "Amazon",
                "titulo": "Título não informado",
                "preco": 25.00,
                "link": "https://amazon.com.br/sem-titulo"
            },
        ]

        mercado_livre.executar_busca_por_titulo.return_value = [
            {
                "loja": "Mercado Livre",
                "titulo": "Livro Dom Casmurro Capa Dura",
                "preco": 32.50,
                "link": "https://mercadolivre.com.br/dom-casmurro"
            },
            {
                "loja": "Mercado Livre",
                "titulo": "Memórias Póstumas de Brás Cubas - Machado de Assis",
                "preco": 28.00,
                "link": "https://mercadolivre.com.br/bras-cubas"
            },
            {
                "loja": "Mercado Livre",
                "titulo": "Marca Página Magnético Kit 10 Unidades",
                "preco": 15.00,
                "link": "https://mercadolivre.com.br/marca-pagina"
            },
        ]

        with patch(
            "services.book_service.ScraperClient",
            side_effect=[amazon, mercado_livre]
        ):
            resposta = await buscar_precos_ofertas("titulo", "Dom Casmurro")

        self.assertEqual(len(resposta.ofertas), 2)
        self.assertEqual(
            [oferta.link for oferta in resposta.ofertas],
            [
                "https://mercadolivre.com.br/dom-casmurro",
                "https://amazon.com.br/dom-casmurro",
            ],
        )

    async def test_busca_continua_se_uma_loja_falhar(self):
        amazon = Mock()
        mercado_livre = Mock()

        amazon.executar_busca_por_titulo.return_value = [
            {
                "loja": "Amazon",
                "titulo": "Dom Casmurro",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro"
            }
        ]

        mercado_livre.executar_busca_por_titulo.side_effect = Exception(
            "Serviço indisponível"
        )

        with patch(
            "services.book_service.ScraperClient",
            side_effect=[amazon, mercado_livre]
        ):

            resposta = await buscar_precos_ofertas(
                "titulo",
                "Dom Casmurro"
            )

        self.assertEqual(len(resposta.ofertas), 1)
        self.assertEqual(resposta.ofertas[0].loja, "Amazon")

    async def test_retorna_502_se_as_duas_lojas_falharem(self):
        amazon = Mock()
        mercado_livre = Mock()

        amazon.executar_busca_por_titulo.side_effect = Exception(
            "Amazon indisponível"
        )

        mercado_livre.executar_busca_por_titulo.side_effect = Exception(
            "Mercado Livre indisponível"
        )

        with patch(
            "services.book_service.ScraperClient",
            side_effect=[amazon, mercado_livre]
        ):

            with self.assertRaises(HTTPException) as contexto:
                await buscar_precos_ofertas(
                    "titulo",
                    "Dom Casmurro"
                )

        self.assertEqual(contexto.exception.status_code, 502)

    def test_ordena_ofertas_do_menor_para_o_maior_preco(self):
        resultados = [
            {
                "loja": "Amazon",
                "preco": 49.90,
                "link": "https://amazon.com.br/livro-a"
            },
            {
                "loja": "Mercado Livre",
                "preco": 29.90,
                "link": "https://mercadolivre.com.br/livro-b"
            },
            {
                "loja": "Amazon",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro-c"
            }
        ]

        ofertas = _preparar_ofertas(resultados)

        self.assertEqual(
            [oferta.preco for oferta in ofertas],
            [29.90, 39.90, 49.90]
        )

    def test_remove_ofertas_com_mesma_url_normalizada(self):
        resultados = [
            {
                "loja": "Amazon",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro#detalhes"
            },
            {
                "loja": "Amazon",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro/"
            },
            {
                "loja": "Mercado Livre",
                "preco": 35.90,
                "link": "https://mercadolivre.com.br/livro"
            }
        ]

        ofertas = _preparar_ofertas(resultados)

        self.assertEqual(len(ofertas), 2)
        self.assertEqual(
            {oferta.loja for oferta in ofertas},
            {"Amazon", "Mercado Livre"}
        )

    def test_descarta_ofertas_com_dados_invalidos(self):
        resultados = [
            {
                "loja": "Amazon",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro-valido"
            },
            {
                "loja": "Amazon",
                "preco": -10,
                "link": "https://amazon.com.br/livro-negativo"
            },
            {
                "loja": "Amazon",
                "preco": 0,
                "link": "https://amazon.com.br/livro-zero"
            },
            {
                "loja": "Amazon",
                "preco": "inválido",
                "link": "https://amazon.com.br/livro-texto"
            },
            {
                "loja": "Amazon",
                "preco": 29.90,
                "link": ""
            },
            {
                "loja": "Amazon",
                "preco": 29.90,
                "link": "ftp://amazon.com.br/livro"
            },
            {
                "loja": "",
                "preco": 29.90,
                "link": "https://amazon.com.br/livro-sem-loja"
            },
            {
                "loja": "Amazon",
                "preco": float("nan"),
                "link": "https://amazon.com.br/livro-nan"
            },
            {
                "loja": "Amazon",
                "preco": float("inf"),
                "link": "https://amazon.com.br/livro-inf"
            }
        ]

        ofertas = _preparar_ofertas(resultados)

        self.assertEqual(len(ofertas), 1)
        self.assertEqual(ofertas[0].loja, "Amazon")
        self.assertEqual(ofertas[0].preco, 39.90)

    async def test_busca_por_isbn_consulta_somente_amazon(self):
        amazon = Mock()

        amazon.executar_scraping.return_value = [
            {
                "loja": "Amazon",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro"
            }
        ]

        with patch(
            "services.book_service.ScraperClient",
            return_value=amazon
        ) as client_class:

            resposta = await buscar_precos_ofertas(
                "isbn",
                "9788535914849"
            )

        self.assertEqual(len(resposta.ofertas), 1)
        self.assertEqual(resposta.ofertas[0].loja, "Amazon")
        client_class.assert_called_once_with()

    def test_preserva_metadados_e_normaliza_capa_das_ofertas(self):
        resultados = [
            {
                "loja": "Amazon",
                "titulo": "Dom Casmurro - Edição Especial",
                "autor": "Machado de Assis",
                "preco": 39.90,
                "link": "https://amazon.com.br/dom-casmurro",
                "images_url": "https://m.media-amazon.com/images/I/capa.jpg",
                "editora": "Companhia das Letras",
                "disponibilidade": "Em estoque",
            },
            {
                "loja": "Mercado Livre",
                "titulo": "Dom Casmurro Capa Dura",
                "autor": "Machado de Assis",
                "preco": 34.50,
                "link": "https://mercadolivre.com.br/dom-casmurro",
                "images_url": ["https://http2.mlstatic.com/capa-ml.jpg"],
                "editora": "Antofágica",
            },
        ]

        ofertas = _preparar_ofertas(resultados)

        self.assertEqual(len(ofertas), 2)
        self.assertEqual(ofertas[0].loja, "Mercado Livre")
        self.assertEqual(ofertas[0].titulo, "Dom Casmurro Capa Dura")
        self.assertEqual(ofertas[0].images_url, "https://http2.mlstatic.com/capa-ml.jpg")
        self.assertEqual(ofertas[1].loja, "Amazon")
        self.assertEqual(ofertas[1].titulo, "Dom Casmurro - Edição Especial")
        self.assertEqual(ofertas[1].images_url, "https://m.media-amazon.com/images/I/capa.jpg")
        self.assertEqual(ofertas[1].autor, "Machado de Assis")
        self.assertEqual(ofertas[1].editora, "Companhia das Letras")


if __name__ == "__main__":
    unittest.main()
