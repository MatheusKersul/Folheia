"""Filtro de relevância por similaridade de título para resultados de scrapers.

Descarta produtos patrocinados, acessórios e livros não relacionados retornados
pelas buscas por título em marketplaces (Amazon, Mercado Livre, etc.) usando
apenas a biblioteca padrão do Python.
"""

from __future__ import annotations

from difflib import SequenceMatcher
import logging
import os
import re
import unicodedata


logger = logging.getLogger("folheia.scraper.filtro_titulo")

LIMIAR_SIMILARIDADE_PADRAO = 0.65

TITULOS_PLACEHOLDER = frozenset({
    "titulo nao informado",
    "sem titulo",
    "nao informado",
})

STOPWORDS = frozenset({
    # Português
    "a",
    "o",
    "as",
    "os",
    "um",
    "uma",
    "uns",
    "umas",
    "de",
    "da",
    "do",
    "das",
    "dos",
    "e",
    "em",
    "na",
    "no",
    "nas",
    "nos",
    "para",
    "por",
    "com",
    "sem",
    "que",
    "se",
    "ao",
    "aos",
    "ou",
    # Inglês (comum em títulos importados/técnicos)
    "the",
    "of",
    "and",
    "in",
    "to",
    "for",
    "on",
    "at",
    "by",
    "with",
    "an",
})


def _obter_limiar_padrao() -> float:
    bruto = os.getenv("SCRAPER_TITULO_LIMIAR_SIMILARIDADE")
    if not bruto:
        return LIMIAR_SIMILARIDADE_PADRAO
    try:
        valor = float(bruto)
    except ValueError:
        logger.warning(
            "Valor inválido em SCRAPER_TITULO_LIMIAR_SIMILARIDADE='%s'. "
            "Usando padrão %.2f.",
            bruto,
            LIMIAR_SIMILARIDADE_PADRAO,
        )
        return LIMIAR_SIMILARIDADE_PADRAO
    return max(0.0, min(1.0, valor))


def normalizar_texto(texto: str | None) -> str:
    """Remove acentos, converte para minúsculas e normaliza espaços/pontuação."""
    if not isinstance(texto, str):
        return ""
    sem_acentos = "".join(
        caractere
        for caractere in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(caractere)
    )
    limpo = re.sub(r"[^a-z0-9]+", " ", sem_acentos.casefold())
    return " ".join(limpo.split())


def _tokenizar_significativos(texto_normalizado: str) -> list[str]:
    tokens = texto_normalizado.split()
    if not tokens:
        return []
    significativos = [token for token in tokens if token not in STOPWORDS]
    return significativos or tokens


def _similaridade_token(token_busca: str, candidatos: list[str]) -> float:
    """Retorna a melhor similaridade de um token da busca contra os candidatos."""
    if not candidatos:
        return 0.0

    if token_busca in candidatos:
        return 1.0

    # Números e palavras muito curtas exigem correspondência exata
    # (evita "1984" casar com "1985" ou "sol" com "sal").
    if token_busca.isdigit() or len(token_busca) <= 3:
        return 0.0

    limiar_token = 0.85 if len(token_busca) == 4 else 0.78
    melhor = 0.0

    for candidato in candidatos:
        if candidato.isdigit():
            continue
        ratio = SequenceMatcher(None, token_busca, candidato).ratio()
        if ratio > melhor:
            melhor = ratio

    return melhor if melhor >= limiar_token else 0.0


def _gerar_candidatos_oferta(tokens_oferta: list[str]) -> list[str]:
    """Inclui tokens individuais e junções adjacentes (ex.: 'domcasmurro')."""
    candidatos = list(tokens_oferta)
    total = len(tokens_oferta)
    for tamanho in (2, 3):
        for i in range(total - tamanho + 1):
            junto = "".join(tokens_oferta[i : i + tamanho])
            if len(junto) >= 6:
                candidatos.append(junto)
    return candidatos


def calcular_similaridade_titulo(
    titulo_pesquisado: str | None,
    titulo_oferta: str | None,
) -> float:
    """Calcula a similaridade assimétrica (0.0 a 1.0) entre a busca e o anúncio.

    Projetada para títulos de marketplaces que frequentemente adicionam
    subtítulos, editora, formato ou autor ao redor do nome real do livro.
    """
    busca_norm = normalizar_texto(titulo_pesquisado)
    oferta_norm = normalizar_texto(titulo_oferta)

    if not busca_norm or not oferta_norm or oferta_norm in TITULOS_PLACEHOLDER:
        return 0.0

    # 1. Frase pesquisada aparece completa respeitando fronteiras de palavra.
    if re.search(rf"(?<!\w){re.escape(busca_norm)}(?!\w)", oferta_norm):
        return 1.0

    tokens_busca = _tokenizar_significativos(busca_norm)
    tokens_oferta = oferta_norm.split()

    if not tokens_busca or not tokens_oferta:
        return 0.0

    # 2. Cobertura dos tokens relevantes da busca dentro do título do anúncio.
    candidatos_simples = list(dict.fromkeys(tokens_oferta))
    candidatos_com_juncoes: list[str] | None = None

    pontuacoes: list[float] = []
    for token in tokens_busca:
        if len(token) >= 6:
            if candidatos_com_juncoes is None:
                candidatos_com_juncoes = list(
                    dict.fromkeys(_gerar_candidatos_oferta(tokens_oferta))
                )
            pontuacao = _similaridade_token(token, candidatos_com_juncoes)
        else:
            pontuacao = _similaridade_token(token, candidatos_simples)
        pontuacoes.append(pontuacao)

    return round(sum(pontuacoes) / len(pontuacoes), 4)


def titulo_compativel(
    titulo_pesquisado: str | None,
    titulo_oferta: str | None,
    limiar: float | None = None,
) -> bool:
    """Indica se o título da oferta é suficientemente parecido com o pesquisado."""
    corte = _obter_limiar_padrao() if limiar is None else limiar
    return calcular_similaridade_titulo(titulo_pesquisado, titulo_oferta) >= corte


def filtrar_ofertas_por_titulo(
    ofertas: list[dict],
    titulo_pesquisado: str,
    limiar: float | None = None,
) -> list[dict]:
    """Filtra ofertas cujo título não corresponde ao livro pesquisado."""
    if not ofertas:
        return []

    if not normalizar_texto(titulo_pesquisado):
        return list(ofertas)

    corte = _obter_limiar_padrao() if limiar is None else limiar
    filtradas: list[dict] = []
    descartadas = 0

    for oferta in ofertas:
        if not isinstance(oferta, dict):
            continue

        titulo_oferta = oferta.get("titulo")
        similaridade = calcular_similaridade_titulo(
            titulo_pesquisado,
            titulo_oferta,
        )

        if similaridade >= corte:
            filtradas.append(oferta)
        else:
            descartadas += 1
            logger.info(
                "Oferta descartada por baixa similaridade de título "
                "(score=%.2f < %.2f, busca='%s', oferta='%s', loja='%s')",
                similaridade,
                corte,
                titulo_pesquisado,
                titulo_oferta,
                oferta.get("loja"),
            )

    if descartadas:
        logger.info(
            "Filtro de título para '%s': %d mantida(s), %d descartada(s).",
            titulo_pesquisado,
            len(filtradas),
            descartadas,
        )

    return filtradas
