import logging
import re
from difflib import SequenceMatcher
from typing import Optional

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Query, Session

from models.book import Edition
from scrappers.filtro_titulo import calcular_similaridade_titulo, normalizar_texto

logger = logging.getLogger("folheia.crud.book")

COLUNAS_SUGESTAO_VALIDAS = frozenset({"titulo", "autor"})


def _eh_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _buscar_primeiro_pg_trgm(
    db: Session, coluna: str, termo: str, apenas_verificadas: bool = True
) -> Optional[Edition]:
    """Fallback fuzzy via pg_trgm + f_unaccent no PostgreSQL quando ILIKE não encontra."""
    if coluna not in COLUNAS_SUGESTAO_VALIDAS or len(termo) < 3:
        return None

    filtro_verificada = "AND verificada = TRUE" if apenas_verificadas else ""
    sql = text(
        f"""
        SELECT id
        FROM editions
        WHERE {coluna} IS NOT NULL
          {filtro_verificada}
          AND (
              public.f_unaccent({coluna}) ILIKE public.f_unaccent(:contem)
              OR public.f_unaccent(:termo) <% public.f_unaccent({coluna})
          )
        ORDER BY
            (CASE WHEN public.f_unaccent({coluna}) ILIKE public.f_unaccent(:prefixo) THEN 1 ELSE 0 END) DESC,
            word_similarity(public.f_unaccent(:termo), public.f_unaccent({coluna})) DESC,
            similarity(public.f_unaccent(:termo), public.f_unaccent({coluna})) DESC
        LIMIT 1
        """
    )

    try:
        with db.begin_nested():
            row = db.execute(
                sql,
                {
                    "termo": termo,
                    "prefixo": f"{termo}%",
                    "contem": f"%{termo}%",
                },
            ).first()
    except SQLAlchemyError as erro:
        logger.debug("Fallback pg_trgm indisponível para %s: %s", coluna, erro)
        return None

    if not row:
        return None
    return db.query(Edition).filter(Edition.id == row[0]).first()


def _filtrar_oficiais(query: Query, apenas_verificadas: bool) -> Query:
    """
    Restringe a consulta ao catálogo oficial.

    Edições próprias (``verificada=False``) nunca entram nas buscas públicas:
    elas são privadas do usuário que as criou.
    """
    if apenas_verificadas:
        return query.filter(Edition.verificada.is_(True))
    return query


def get_book_by_isbn(
    db: Session, isbn: str, apenas_verificadas: bool = True
) -> Optional[Edition]:
    """
    Busca um livro pelo ISBN-13 (removendo hifens e espaços) utilizando SQLAlchemy ORM.
    """
    clean_isbn = isbn.replace("-", "").strip()
    query = db.query(Edition).filter(Edition.isbn_13 == clean_isbn)
    return _filtrar_oficiais(query, apenas_verificadas).first()


def get_book_by_title(
    db: Session, title: str, apenas_verificadas: bool = True
) -> Optional[Edition]:
    """
    Busca o primeiro livro correspondente ao título (ILIKE com fallback pg_trgm/unaccent).
    """
    termo_limpo = title.strip()
    query = db.query(Edition).filter(Edition.titulo.ilike(f"%{termo_limpo}%"))
    encontrado = _filtrar_oficiais(query, apenas_verificadas).first()
    if encontrado or not _eh_postgresql(db):
        return encontrado
    return _buscar_primeiro_pg_trgm(
        db, "titulo", termo_limpo, apenas_verificadas=apenas_verificadas
    )


def get_book_by_author(
    db: Session, author: str, apenas_verificadas: bool = True
) -> Optional[Edition]:
    """
    Busca o primeiro livro correspondente ao autor (ILIKE com fallback pg_trgm/unaccent).
    """
    termo_limpo = author.strip()
    query = db.query(Edition).filter(Edition.autor.ilike(f"%{termo_limpo}%"))
    encontrado = _filtrar_oficiais(query, apenas_verificadas).first()
    if encontrado or not _eh_postgresql(db):
        return encontrado
    return _buscar_primeiro_pg_trgm(
        db, "autor", termo_limpo, apenas_verificadas=apenas_verificadas
    )


def find_book(
    db: Session, tipo: str, termo: str, apenas_verificadas: bool = True
) -> Optional[Edition]:
    """
    Despacha a busca do livro com base no critério: 'isbn', 'titulo' ou 'autor'.
    Lança ValueError se o tipo de busca for inválido.
    """
    tipo_normalizado = (tipo or "").strip().lower()
    if tipo_normalizado == "isbn":
        return get_book_by_isbn(db, termo, apenas_verificadas=apenas_verificadas)
    elif tipo_normalizado == "titulo":
        return get_book_by_title(db, termo, apenas_verificadas=apenas_verificadas)
    elif tipo_normalizado == "autor":
        return get_book_by_author(db, termo, apenas_verificadas=apenas_verificadas)
    else:
        raise ValueError(f"Tipo de busca inválido: '{tipo}'. Tipos válidos: 'isbn', 'titulo', 'autor'.")


def _deduplicar_sugestoes(
    registros: list[dict], tipo: str, limite: int
) -> list[dict]:
    """Remove edições duplicadas mantendo a melhor correspondência por obra ou autor."""
    vistos: set[tuple[str, ...]] = set()
    resultado: list[dict] = []

    for item in registros:
        titulo = (item.get("titulo") or "").strip()
        autor = (item.get("autor") or "").strip() or None
        isbn = (item.get("isbn") or "").strip() or None

        if tipo == "autor":
            if not autor:
                continue
            chave = (normalizar_texto(autor),)
        elif tipo == "isbn":
            if not isbn:
                continue
            chave = (isbn,)
        else:
            if not titulo:
                continue
            chave = (normalizar_texto(titulo), normalizar_texto(autor or ""))

        if chave in vistos:
            continue
        vistos.add(chave)

        resultado.append(
            {
                "isbn": isbn,
                "titulo": titulo or (autor or isbn or ""),
                "autor": autor,
                "editora": item.get("editora"),
                "images_url": item.get("images_url"),
            }
        )
        if len(resultado) >= limite:
            break

    return resultado


def _sugerir_pg_trgm(
    db: Session, coluna: str, termo: str, limite: int
) -> Optional[list[dict]]:
    """Consulta sugestões via pg_trgm + f_unaccent no PostgreSQL."""
    if coluna not in COLUNAS_SUGESTAO_VALIDAS:
        return []

    limite_bruto = max(limite * 4, 24)
    usar_trgm = len(termo) >= 3
    condicao_busca = (
        f"(public.f_unaccent({coluna}) ILIKE public.f_unaccent(:contem) "
        f"OR public.f_unaccent(:termo) <% public.f_unaccent({coluna}))"
        if usar_trgm
        else f"public.f_unaccent({coluna}) ILIKE public.f_unaccent(:contem)"
    )

    sql = text(
        f"""
        SELECT
            isbn_13,
            titulo,
            autor,
            editora,
            images_url
        FROM editions
        WHERE verificada = TRUE
          AND {coluna} IS NOT NULL
          AND {condicao_busca}
        ORDER BY
            (CASE WHEN public.f_unaccent({coluna}) ILIKE public.f_unaccent(:prefixo) THEN 1 ELSE 0 END) DESC,
            word_similarity(public.f_unaccent(:termo), public.f_unaccent({coluna})) DESC,
            similarity(public.f_unaccent(:termo), public.f_unaccent({coluna})) DESC,
            (images_url IS NOT NULL) DESC
        LIMIT :limite_bruto
        """
    )

    try:
        with db.begin_nested():
            rows = db.execute(
                sql,
                {
                    "termo": termo,
                    "prefixo": f"{termo}%",
                    "contem": f"%{termo}%",
                    "limite_bruto": limite_bruto,
                },
            ).mappings().all()
    except SQLAlchemyError as erro:
        logger.warning(
            "pg_trgm/f_unaccent indisponível em sugerir_livros (%s); usando fallback: %s",
            coluna,
            erro,
        )
        return None

    return [
        {
            "isbn": row["isbn_13"],
            "titulo": row["titulo"],
            "autor": row["autor"],
            "editora": row["editora"],
            "images_url": row["images_url"],
        }
        for row in rows
    ]


def _pontuar_texto_fallback(termo_norm: str, candidato: str) -> tuple[int, float, float]:
    """Calcula (match_prefixo, score_relevancia, score_global) para fallback sem pg_trgm."""
    cand_norm = normalizar_texto(candidato)
    if not termo_norm or not cand_norm:
        return (0, 0.0, 0.0)

    if cand_norm.startswith(termo_norm):
        return (2, 1.0, SequenceMatcher(None, termo_norm, cand_norm).ratio())

    if termo_norm in cand_norm:
        return (1, 0.95, SequenceMatcher(None, termo_norm, cand_norm).ratio())

    if len(termo_norm) < 3:
        return (0, 0.0, 0.0)

    sim_tokens = calcular_similaridade_titulo(termo_norm, cand_norm)
    sim_global = SequenceMatcher(None, termo_norm, cand_norm).ratio()
    melhor_palavra = max(
        (SequenceMatcher(None, termo_norm, tok).ratio() for tok in cand_norm.split()),
        default=0.0,
    )
    score = max(sim_tokens, sim_global, melhor_palavra if len(termo_norm) >= 4 else 0.0)
    return (0, score, sim_global)


def _sugerir_fallback(
    db: Session, tipo: str, termo: str, limite: int
) -> list[dict]:
    """Fallback compatível com SQLite e bancos PostgreSQL sem migração pg_trgm."""
    campo = Edition.titulo if tipo == "titulo" else Edition.autor
    termo_norm = normalizar_texto(termo)
    limite_bruto = max(limite * 4, 24)

    # 1. Busca direta por ILIKE (rápida e cobre prefixos/substrings exatos)
    candidatos = (
        db.query(Edition)
        .filter(
            Edition.verificada.is_(True),
            campo.isnot(None),
            campo.ilike(f"%{termo}%"),
        )
        .limit(limite_bruto)
        .all()
    )

    # 2. Se poucos resultados, amplia com amostra limitada para tolerar acentos e typos
    if len(candidatos) < limite and len(termo_norm) >= 2:
        ids_existentes = {ed.id for ed in candidatos}
        amostra_extra = (
            db.query(Edition)
            .filter(Edition.verificada.is_(True), campo.isnot(None))
            .limit(300)
            .all()
        )
        for ed in amostra_extra:
            if ed.id not in ids_existentes:
                candidatos.append(ed)
                ids_existentes.add(ed.id)

    ranqueados: list[tuple[tuple[int, float, float, int], dict]] = []
    limiar = 0.60 if len(termo_norm) >= 3 else 0.90

    for ed in candidatos:
        valor_campo = ed.titulo if tipo == "titulo" else ed.autor
        if not valor_campo:
            continue
        match_prefixo, score, sim_global = _pontuar_texto_fallback(
            termo_norm, valor_campo
        )
        if match_prefixo == 0 and score < limiar:
            continue
        ranqueados.append(
            (
                (match_prefixo, score, sim_global, 1 if ed.images_url else 0),
                {
                    "isbn": ed.isbn_13,
                    "titulo": ed.titulo,
                    "autor": ed.autor,
                    "editora": ed.editora,
                    "images_url": ed.images_url,
                },
            )
        )

    ranqueados.sort(key=lambda par: par[0], reverse=True)
    return [item for _, item in ranqueados]


def sugerir_livros(
    db: Session,
    tipo: str,
    termo: str,
    limite: int = 8,
) -> list[dict]:
    """
    Retorna sugestões de autocomplete de edições oficiais (verificada=True).

    - ``titulo`` / ``autor``: usa PostgreSQL ``pg_trgm`` + ``f_unaccent`` (com fallback seguro).
    - ``isbn``: busca por prefixo no índice B-tree de ``isbn_13``.
    """
    tipo_normalizado = (tipo or "").strip().lower()
    if tipo_normalizado not in {"titulo", "autor", "isbn"}:
        raise ValueError(
            f"Tipo de busca inválido: '{tipo}'. Tipos válidos: 'isbn', 'titulo', 'autor'."
        )

    termo_limpo = (termo or "").strip()
    limite_efetivo = max(1, min(int(limite), 15))

    if tipo_normalizado == "isbn":
        isbn_limpo = re.sub(r"[\s-]", "", termo_limpo)
        if len(isbn_limpo) < 3:
            return []
        edicoes = (
            db.query(Edition)
            .filter(
                Edition.verificada.is_(True),
                Edition.isbn_13.isnot(None),
                Edition.isbn_13.like(f"{isbn_limpo}%"),
            )
            .order_by(Edition.isbn_13.asc())
            .limit(limite_efetivo)
            .all()
        )
        return _deduplicar_sugestoes(
            [
                {
                    "isbn": ed.isbn_13,
                    "titulo": ed.titulo,
                    "autor": ed.autor,
                    "editora": ed.editora,
                    "images_url": ed.images_url,
                }
                for ed in edicoes
            ],
            tipo="isbn",
            limite=limite_efetivo,
        )

    if len(termo_limpo) < 2:
        return []

    brutos: Optional[list[dict]] = None
    if _eh_postgresql(db):
        brutos = _sugerir_pg_trgm(db, tipo_normalizado, termo_limpo, limite_efetivo)

    if brutos is None:
        brutos = _sugerir_fallback(db, tipo_normalizado, termo_limpo, limite_efetivo)

    return _deduplicar_sugestoes(brutos, tipo=tipo_normalizado, limite=limite_efetivo)


def get_edition_by_id(db: Session, edition_id: int) -> Optional[Edition]:
    """Busca uma edição pelo seu identificador primário, sem filtro de visibilidade."""
    return db.query(Edition).filter(Edition.id == edition_id).first()


def get_verified_edition_by_isbn(db: Session, isbn: str) -> Optional[Edition]:
    """
    Busca uma edição OFICIAL pelo ISBN.

    Usado para impedir que uma edição própria repita o ISBN de uma obra já
    existente no catálogo.
    """
    clean_isbn = (isbn or "").replace("-", "").strip()
    if not clean_isbn:
        return None
    return (
        db.query(Edition)
        .filter(Edition.isbn_13 == clean_isbn, Edition.verificada.is_(True))
        .first()
    )


def edicao_visivel_para(edition: Edition, usuario_id: int) -> bool:
    """
    Regra única de visibilidade de uma edição.

    - Catálogo oficial (``verificada=True``): visível para todos.
    - Edição própria (``verificada=False``): visível apenas ao criador.
    """
    if edition is None:
        return False
    if bool(edition.verificada):
        return True
    return edition.id_usuario_criador is not None and edition.id_usuario_criador == usuario_id


def get_edition_visible_to(
    db: Session, edition_id: int, usuario_id: int
) -> Optional[Edition]:
    """
    Retorna a edição apenas se ela for visível para o usuário informado.

    Caso contrário retorna ``None`` — o chamador deve responder 404 para não
    revelar a existência de edições privadas de terceiros.
    """
    edition = get_edition_by_id(db, edition_id)
    if edition is None or not edicao_visivel_para(edition, usuario_id):
        return None
    return edition


def salvar_ou_atualizar_edicao_scraped(
    db: Session, dados: dict, s3_images_url: Optional[str] = None
) -> Edition:
    """
    Salva uma nova edição oficial proveniente de scraping no RDS ou atualiza
    uma existente se o ISBN-13 já estiver cadastrado.
    """
    isbn_bruto = dados.get("isbn_13") or dados.get("isbn") or ""
    clean_isbn = isbn_bruto.replace("-", "").strip()

    edition = None
    if clean_isbn:
        edition = get_verified_edition_by_isbn(db, clean_isbn)

    final_image_url = s3_images_url or dados.get("images_url")

    if edition:
        if final_image_url and (not edition.images_url or "s3" in final_image_url):
            edition.images_url = final_image_url

        if not edition.editora and dados.get("editora"):
            edition.editora = dados.get("editora")
        if not edition.data_publicacao and dados.get("data_publicacao"):
            edition.data_publicacao = str(dados.get("data_publicacao"))
        if not edition.formato and dados.get("formato"):
            edition.formato = dados.get("formato")
        if not edition.num_paginas and dados.get("num_paginas"):
            try:
                edition.num_paginas = int(dados.get("num_paginas"))
            except (ValueError, TypeError):
                pass
        if not edition.autor and dados.get("autor"):
            edition.autor = dados.get("autor")
        if not edition.titulo and dados.get("titulo"):
            edition.titulo = dados.get("titulo")

        db.commit()
        db.refresh(edition)
        return edition

    num_paginas = None
    if dados.get("num_paginas"):
        try:
            num_paginas = int(dados.get("num_paginas"))
        except (ValueError, TypeError):
            num_paginas = None

    nova_edicao = Edition(
        isbn_13=clean_isbn if clean_isbn else None,
        titulo=dados.get("titulo"),
        autor=dados.get("autor"),
        editora=dados.get("editora"),
        data_publicacao=str(dados.get("data_publicacao")) if dados.get("data_publicacao") else None,
        formato=dados.get("formato"),
        num_paginas=num_paginas,
        images_url=final_image_url,
        verificada=True,
        id_usuario_criador=None,
    )

    db.add(nova_edicao)
    db.commit()
    db.refresh(nova_edicao)
    return nova_edicao

