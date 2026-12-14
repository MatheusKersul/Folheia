"""
Migração idempotente para busca fuzzy e autocomplete com PostgreSQL ``pg_trgm`` + ``unaccent``.

Aplica no PostgreSQL (AWS RDS):
1. Ativa as extensões nativas ``pg_trgm`` e ``unaccent``;
2. Cria a função ``IMMUTABLE`` ``public.f_unaccent(text)`` para permitir índices sem acento;
3. Cria índices parciais ``GIN`` (``gin_trgm_ops``) em ``editions.titulo`` e ``editions.autor``
   apenas para edições verificadas (``verificada = TRUE``), utilizando ``CONCURRENTLY``
   para não bloquear leituras/escritas em produção.

Uso (a partir de ``backend/``):
    python database/migrate_trgm.py
    python database/migrate_trgm.py --dry-run
"""
import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text  # noqa: E402

from core.database import engine  # noqa: E402

COMANDOS_TRANSACIONAIS = [
    "CREATE EXTENSION IF NOT EXISTS pg_trgm",
    "CREATE EXTENSION IF NOT EXISTS unaccent",
    """
    CREATE OR REPLACE FUNCTION public.f_unaccent(text)
    RETURNS text
    LANGUAGE sql
    IMMUTABLE
    PARALLEL SAFE
    STRICT
    AS $func$
        SELECT public.unaccent('public.unaccent', $1)
    $func$
    """,
]

COMANDOS_INDICES = [
    """
    CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_editions_titulo_trgm
        ON editions USING GIN (public.f_unaccent(titulo) gin_trgm_ops)
        WHERE verificada = TRUE AND titulo IS NOT NULL
    """,
    """
    CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_editions_autor_trgm
        ON editions USING GIN (public.f_unaccent(autor) gin_trgm_ops)
        WHERE verificada = TRUE AND autor IS NOT NULL
    """,
]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ativa pg_trgm/unaccent e cria índices GIN de autocomplete em editions."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Apenas exibe o SQL, sem executar."
    )
    args = parser.parse_args()

    todos = COMANDOS_TRANSACIONAIS + COMANDOS_INDICES

    if args.dry_run:
        for indice, comando in enumerate(todos, start=1):
            print(f"--- [{indice}/{len(todos)}] ---")
            print(comando.strip())
        print("\n[dry-run] Nenhuma alteração foi aplicada.")
        return 0

    dialeto = engine.dialect.name
    if dialeto != "postgresql":
        print(
            f"[ERRO] Este script é específico para PostgreSQL (dialeto atual: {dialeto})."
        )
        return 1

    print(f"[1/2] Ativando extensões e função f_unaccent ({len(COMANDOS_TRANSACIONAIS)} comandos)...")
    with engine.begin() as conexao:
        for indice, comando in enumerate(COMANDOS_TRANSACIONAIS, start=1):
            print(f"  [{indice}/{len(COMANDOS_TRANSACIONAIS)}] executando...")
            conexao.execute(text(comando))

    print(
        f"[2/2] Criando índices GIN CONCURRENTLY ({len(COMANDOS_INDICES)} comandos)..."
    )
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conexao:
        for indice, comando in enumerate(COMANDOS_INDICES, start=1):
            print(f"  [{indice}/{len(COMANDOS_INDICES)}] criando índice (pode levar alguns segundos)...")
            conexao.execute(text(comando))

    print("Migração pg_trgm + unaccent concluída com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
