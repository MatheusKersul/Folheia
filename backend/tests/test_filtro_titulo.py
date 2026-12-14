import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from scrappers.filtro_titulo import (
    calcular_similaridade_titulo,
    filtrar_ofertas_por_titulo,
    normalizar_texto,
    titulo_compativel,
)
from scrappers.scraper_amazon_titulo import executar_scraping_amazon_por_titulo
from scrappers.scraper_mercadolivre import executar_scraping_mercado_livre_por_titulo


class TestFiltroTitulo(unittest.TestCase):

    def test_normalizar_texto_remove_acentos_e_pontuacao(self):
        self.assertEqual(
            normalizar_texto("O Pequeno Príncipe: Edição Especial (Capa Dura)!"),
            "o pequeno principe edicao especial capa dura",
        )
        self.assertEqual(normalizar_texto("É Assim que Acaba"), "e assim que acaba")
        self.assertEqual(normalizar_texto(None), "")

    def test_aceita_titulos_longos_de_marketplace_e_box(self):
        casos_validos = [
            ("Dom Casmurro", "Dom Casmurro - Edição Especial Capa Dura com Fitilho"),
            ("Dom Casmurro", "Livro Dom Casmurro - Machado de Assis (Edição Comentada)"),
            ("Dom Casmurro", "Box Machado de Assis: Dom Casmurro, Memórias Póstumas e Quincas Borba"),
            ("O Pequeno Príncipe", "Livro O Pequeno Principe Edição de Luxo com Aquarelas"),
            ("1984", "1984 - George Orwell (Edição Especial)"),
            ("Duna", "Duna: livro 1 - Frank Herbert"),
            ("É Assim que Acaba", "E assim que acaba - Colleen Hoover"),
            ("Código Limpo", "Código Limpo: Habilidades Práticas do Agile Software"),
            ("Harry Potter e a Pedra Filosofal", "Harry Potter e a Pedra Filosofal: 1 - Capa Dura"),
        ]
        for busca, anuncio in casos_validos:
            with self.subTest(busca=busca, anuncio=anuncio):
                self.assertTrue(
                    titulo_compativel(busca, anuncio),
                    f"Esperava compatível para busca='{busca}' e anuncio='{anuncio}' "
                    f"(score={calcular_similaridade_titulo(busca, anuncio)})",
                )

    def test_tolera_pequenos_erros_de_digitacao_e_palavras_juntas(self):
        casos_fuzzy = [
            ("Dom Casmuro", "Dom Casmurro - Machado de Assis"),
            ("Pequno Principe", "O Pequeno Príncipe - Capa Dura"),
            ("Hary Poter e a Pedra Filosofal", "Harry Potter e a Pedra Filosofal"),
            ("O Hobit", "O Hobbit - Edição com pôster"),
            ("domcasmurro", "Dom Casmurro - Edição de Bolso"),
            ("senhor dos aneis", "O Senhor dos Anéis: A Sociedade do Anel"),
        ]
        for busca, anuncio in casos_fuzzy:
            with self.subTest(busca=busca, anuncio=anuncio):
                self.assertTrue(
                    titulo_compativel(busca, anuncio),
                    f"Esperava compatível para busca='{busca}' e anuncio='{anuncio}' "
                    f"(score={calcular_similaridade_titulo(busca, anuncio)})",
                )

    def test_rejeita_patrocinados_acessorios_e_outros_livros(self):
        casos_invalidos = [
            ("Dom Casmurro", "Kindle 11ª Geração - Mais leve e compacto"),
            ("Dom Casmurro", "Marca Página Magnético Kit 10 Unidades"),
            ("Dom Casmurro", "Memórias Póstumas de Brás Cubas - Machado de Assis"),
            ("Dom Casmurro", "Quincas Borba - Edição Clássica"),
            ("Dom Casmurro", "Café Especial Torra Média 500g"),
            ("Dom Casmurro", "Título não informado"),
            ("Dom Casmurro", ""),
            ("Dom Casmurro", None),
            ("O Pequeno Príncipe", "O Príncipe - Nicolau Maquiavel"),
            ("O Pequeno Príncipe", "Pequeno Manual Antirracista"),
            ("É Assim que Acaba", "É Assim que Começa - Colleen Hoover"),
            ("Alice Através do Espelho", "Alice no País das Maravilhas"),
            ("Harry Potter e a Pedra Filosofal", "Harry Potter e a Câmara Secreta"),
            ("O Senhor dos Anéis A Sociedade do Anel", "O Senhor dos Anéis As Duas Torres"),
            ("1984", "1985 - Outro Livro Qualquer"),
            ("1984", "A Revolução dos Bichos - George Orwell"),
            ("Duna", "Luna e o Dragão"),
            ("Duna 2", "Duna 1 - Frank Herbert"),
        ]
        for busca, anuncio in casos_invalidos:
            with self.subTest(busca=busca, anuncio=anuncio):
                self.assertFalse(
                    titulo_compativel(busca, anuncio),
                    f"Esperava rejeição para busca='{busca}' e anuncio='{anuncio}' "
                    f"(score={calcular_similaridade_titulo(busca, anuncio)})",
                )

    def test_respeita_limiar_configurado_via_env(self):
        # "Dom Casmuro" vs "Dom Casmurro" tem score ~0.97: passa no padrão (0.65),
        # mas é rejeitado quando o limiar via env sobe para 0.98.
        self.assertTrue(titulo_compativel("Dom Casmuro", "Dom Casmurro"))
        with patch.dict(os.environ, {"SCRAPER_TITULO_LIMIAR_SIMILARIDADE": "0.98"}):
            self.assertFalse(titulo_compativel("Dom Casmuro", "Dom Casmurro"))
            self.assertTrue(titulo_compativel("Dom Casmurro", "Dom Casmurro - Capa Dura"))

    def test_filtrar_ofertas_por_titulo_mantem_apenas_relevantes(self):
        ofertas = [
            {"loja": "Amazon", "titulo": "Dom Casmurro - Capa Dura", "preco": 39.9},
            {"loja": "Amazon", "titulo": "Luminária de Leitura LED", "preco": 29.9},
            {"loja": "Mercado Livre", "titulo": "Livro Dom Casmurro", "preco": 34.0},
        ]
        filtradas = filtrar_ofertas_por_titulo(ofertas, "Dom Casmurro")
        self.assertEqual(len(filtradas), 2)
        self.assertEqual(
            [o["titulo"] for o in filtradas],
            ["Dom Casmurro - Capa Dura", "Livro Dom Casmurro"],
        )

    @patch("scrappers.scraper_amazon_titulo.executar_scraper")
    def test_scraper_amazon_por_titulo_filtra_patrocinados(self, mock_executar):
        mock_executar.return_value = [
            {
                "title": "Dom Casmurro - Edição de Luxo",
                "author": "Machado de Assis",
                "current_price": {"value": 44.90, "currency": "BRL"},
                "product_page_url": "https://www.amazon.com.br/dp/111",
            },
            {
                "title": "Kindle Paperwhite 16 GB (Patrocinado)",
                "author": "Amazon",
                "current_price": {"value": 799.00, "currency": "BRL"},
                "product_page_url": "https://www.amazon.com.br/dp/222",
            },
            {
                "title": "Memórias Póstumas de Brás Cubas",
                "author": "Machado de Assis",
                "current_price": {"value": 35.00, "currency": "BRL"},
                "product_page_url": "https://www.amazon.com.br/dp/333",
            },
        ]

        ofertas = executar_scraping_amazon_por_titulo("Dom Casmurro")
        self.assertEqual(len(ofertas), 1)
        self.assertEqual(ofertas[0]["titulo"], "Dom Casmurro - Edição de Luxo")

    @patch("scrappers.scraper_mercadolivre.executar_scraper_por_titulo")
    def test_scraper_mercadolivre_por_titulo_filtra_patrocinados(self, mock_executar):
        mock_executar.return_value = [
            {
                "titulo": "Livro O Pequeno Príncipe Capa Dura",
                "autor": "Antoine de Saint-Exupéry",
                "preco": 29.90,
                "link": "https://www.mercadolivre.com.br/item-1",
            },
            {
                "titulo": "O Príncipe - Nicolau Maquiavel",
                "autor": "Maquiavel",
                "preco": 22.00,
                "link": "https://www.mercadolivre.com.br/item-2",
            },
            {
                "titulo": "Suporte Para Livros Acrílico Transparente",
                "autor": None,
                "preco": 49.90,
                "link": "https://www.mercadolivre.com.br/item-3",
            },
        ]

        ofertas = executar_scraping_mercado_livre_por_titulo("O Pequeno Príncipe")
        self.assertEqual(len(ofertas), 1)
        self.assertEqual(ofertas[0]["titulo"], "Livro O Pequeno Príncipe Capa Dura")


if __name__ == "__main__":
    unittest.main()
