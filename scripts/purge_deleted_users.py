#!/usr/bin/env python3
"""Rotina de retenção: remove definitivamente contas já anonimizadas.

Contas com ``status='deleted'`` e ``deleted_at`` anterior ao prazo de retenção
são apagadas do banco. A trilha de auditoria é preservada e o vínculo com o
usuário passa a ser NULL (FK ON DELETE SET NULL).

Uso (a partir da raiz do repositório):
    python scripts/purge_deleted_users.py --dias 30 --dry-run
    python scripts/purge_deleted_users.py --dias 30
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
for caminho in (str(REPO_ROOT), str(BACKEND_DIR)):
    if caminho not in sys.path:
        sys.path.insert(0, caminho)

from sqlalchemy import text  # noqa: E402

from core.database import engine  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Purga contas anonimizadas após o prazo de retenção."
    )
    parser.add_argument("--dias", type=int, default=30, help="Prazo de retenção em dias.")
    parser.add_argument("--dry-run", action="store_true", help="Somente contabiliza.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    limite = datetime.now(timezone.utc) - timedelta(days=max(0, args.dias))

    with engine.begin() as conexao:
        total = conexao.execute(
            text(
                "SELECT COUNT(*) FROM users "
                "WHERE status = 'deleted' AND deleted_at IS NOT NULL AND deleted_at < :limite"
            ),
            {"limite": limite},
        ).scalar_one()

        print(f"Contas anonimizadas elegíveis para purga: {total}")
        if args.dry_run or total == 0:
            print("[dry-run] Nenhuma conta removida." if args.dry_run else "Nada a fazer.")
            return 0

        removidas = conexao.execute(
            text(
                "DELETE FROM users "
                "WHERE status = 'deleted' AND deleted_at IS NOT NULL AND deleted_at < :limite"
            ),
            {"limite": limite},
        ).rowcount

    print(f"Contas removidas definitivamente: {removidas}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
