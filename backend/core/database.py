from contextlib import contextmanager
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from core.config import (
    DATABASE_URL,
    DATABASE_URL_REPLICA,
    DB_MAX_OVERFLOW,
    DB_POOL_SIZE,
    DB_SSLMODE,
)


def _criar_engine(url: str, *, pool_size: int, max_overflow: int):
    kwargs = {"pool_pre_ping": True}
    if url.startswith("postgres"):
        kwargs["pool_size"] = pool_size
        kwargs["max_overflow"] = max_overflow
        if DB_SSLMODE:
            kwargs["connect_args"] = {"sslmode": DB_SSLMODE}
    return create_engine(url, **kwargs)


engine = _criar_engine(
    DATABASE_URL,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
)

engine_replica = _criar_engine(
    DATABASE_URL_REPLICA or DATABASE_URL,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
SessionReplica = sessionmaker(autocommit=False, autoflush=False, bind=engine_replica)
Base = declarative_base()


# --- Dependências para rotas FastAPI ---

def get_db() -> Generator:
    """
    Dependência FastAPI para a instância Primária (Escrita / Modificação).
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_db_read() -> Generator:
    """
    Dependência FastAPI para a Réplica de Leitura.
    Ideal para rotas 100% de leitura (como busca de catálogo).
    """
    db = SessionReplica()
    try:
        yield db
    finally:
        db.close()


# --- Context Managers para uso direto em scripts / workers / services ---

@contextmanager
def db_session() -> Generator:
    """
    Context manager para uso direto da sessão primária fora do FastAPI:
    
    Exemplo:
        with db_session() as db:
            usuario = db.query(User).first()
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def db_read_session() -> Generator:
    """
    Context manager para uso direto da réplica fora do FastAPI:
    
    Exemplo:
        with db_read_session() as db:
            livros = db.query(Edition).all()
    """
    db = SessionReplica()
    try:
        yield db
    finally:
        db.close()
