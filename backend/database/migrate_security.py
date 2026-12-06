"""
Migração idempotente do PRD de segurança (MFA, privacidade, auditoria e admin).

Aplica, em uma única transação no PostgreSQL:
1. novas colunas em ``users`` (verificação de e-mail, MFA, status e timestamps);
2. tabelas ``consents`` e ``audit_log`` (LGPD/GDPR);
3. tabelas ``book_sources`` e ``moderation_reports`` (painel administrativo);
4. fontes iniciais de livrarias.

Uso (a partir de ``backend/``):
    python database/migrate_security.py
    python database/migrate_security.py --dry-run
"""
import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text  # noqa: E402

from core.database import engine  # noqa: E402

COMANDOS = [
    # ---------------------------------------------------------------- users
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret VARCHAR(64)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'active'",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()",
    "CREATE INDEX IF NOT EXISTS ix_users_status ON users (status)",
    # ------------------------------------------------------------ consents
    """
    CREATE TABLE IF NOT EXISTS consents (
        id SERIAL PRIMARY KEY,
        id_usuario INTEGER NOT NULL,
        finalidade VARCHAR(80) NOT NULL,
        concedido BOOLEAN NOT NULL DEFAULT TRUE,
        versao_politica VARCHAR(20) NOT NULL DEFAULT '1.0',
        criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        revogado_em TIMESTAMPTZ,
        CONSTRAINT fk_consents_usuario
            FOREIGN KEY (id_usuario) REFERENCES users(id) ON DELETE CASCADE,
        CONSTRAINT uq_consent_usuario_finalidade
            UNIQUE (id_usuario, finalidade)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_consents_usuario ON consents (id_usuario)",
    "CREATE INDEX IF NOT EXISTS ix_consents_finalidade ON consents (finalidade)",
    # ----------------------------------------------------------- audit_log
    """
    CREATE TABLE IF NOT EXISTS audit_log (
        id SERIAL PRIMARY KEY,
        id_usuario INTEGER,
        acao VARCHAR(80) NOT NULL,
        entidade VARCHAR(80),
        entidade_id VARCHAR(80),
        ip VARCHAR(64),
        user_agent VARCHAR(255),
        request_id VARCHAR(80),
        detalhes TEXT,
        criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT fk_audit_usuario
            FOREIGN KEY (id_usuario) REFERENCES users(id) ON DELETE SET NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_audit_log_usuario ON audit_log (id_usuario)",
    "CREATE INDEX IF NOT EXISTS ix_audit_log_acao ON audit_log (acao)",
    "CREATE INDEX IF NOT EXISTS ix_audit_log_entidade ON audit_log (entidade)",
    "CREATE INDEX IF NOT EXISTS ix_audit_log_criado_em ON audit_log (criado_em)",
    "CREATE INDEX IF NOT EXISTS ix_audit_log_request_id ON audit_log (request_id)",
    # --------------------------------------------------------- book_sources
    """
    CREATE TABLE IF NOT EXISTS book_sources (
        id SERIAL PRIMARY KEY,
        nome VARCHAR(120) NOT NULL UNIQUE,
        base_url VARCHAR(500),
        ativo BOOLEAN NOT NULL DEFAULT TRUE,
        prioridade INTEGER NOT NULL DEFAULT 100,
        observacoes TEXT,
        criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_book_sources_nome ON book_sources (nome)",
    # --------------------------------------------------- moderation_reports
    """
    CREATE TABLE IF NOT EXISTS moderation_reports (
        id SERIAL PRIMARY KEY,
        id_usuario INTEGER,
        entidade VARCHAR(40) NOT NULL DEFAULT 'edition',
        entidade_id INTEGER NOT NULL,
        motivo VARCHAR(80) NOT NULL,
        descricao TEXT,
        status VARCHAR(20) NOT NULL DEFAULT 'aberto',
        decisao TEXT,
        resolvido_por INTEGER,
        criado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        resolvido_em TIMESTAMPTZ,
        CONSTRAINT fk_moderation_autor
            FOREIGN KEY (id_usuario) REFERENCES users(id) ON DELETE SET NULL,
        CONSTRAINT fk_moderation_moderador
            FOREIGN KEY (resolvido_por) REFERENCES users(id) ON DELETE SET NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_moderation_status ON moderation_reports (status)",
    "CREATE INDEX IF NOT EXISTS ix_moderation_entidade ON moderation_reports (entidade_id)",
    "CREATE INDEX IF NOT EXISTS ix_moderation_criado_em ON moderation_reports (criado_em)",
    # --------------------------------------------------------- seed fontes
    """
    INSERT INTO book_sources (nome, base_url, prioridade)
    SELECT 'Amazon Brasil', 'https://www.amazon.com.br', 10
    WHERE NOT EXISTS (SELECT 1 FROM book_sources WHERE nome = 'Amazon Brasil')
    """,
    """
    INSERT INTO book_sources (nome, base_url, prioridade)
    SELECT 'Mercado Livre', 'https://www.mercadolivre.com.br', 20
    WHERE NOT EXISTS (SELECT 1 FROM book_sources WHERE nome = 'Mercado Livre')
    """,
]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migra o schema para MFA, privacidade, auditoria e painel admin."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Apenas exibe o SQL, sem executar."
    )
    args = parser.parse_args()

    dialeto = engine.dialect.name
    if dialeto != "postgresql":
        print(
            f"[ERRO] Este script é específico para PostgreSQL (dialeto atual: {dialeto})."
        )
        return 1

    if args.dry_run:
        for indice, comando in enumerate(COMANDOS, start=1):
            print(f"--- [{indice}/{len(COMANDOS)}] ---")
            print(comando.strip())
        print("\n[dry-run] Nenhuma alteração foi aplicada.")
        return 0

    print(f"[1/{len(COMANDOS)}] Aplicando migração em transação única...")
    with engine.begin() as conexao:
        for indice, comando in enumerate(COMANDOS, start=1):
            print(f"  [{indice}/{len(COMANDOS)}] executando...")
            conexao.execute(text(comando))

    print("Migração de segurança concluída com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
