import os
import re
import socket
from pathlib import Path
from dotenv import load_dotenv

# Carrega o .env localizado na pasta backend ou no diretório atual
backend_dir = Path(__file__).resolve().parent.parent
env_path = backend_dir / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()

# Configurações do Banco de Dados PostgreSQL (RDS)
DB_USER = os.getenv("DB_USER", "")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_HOST = os.getenv("DB_HOST", "")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "")
DB_REPLICA_HOST = os.getenv("DB_REPLICA_HOST", "").strip()

# URL de conexão da instância primária (escrita)
DATABASE_URL = (
    os.getenv("DATABASE_URL")
    or f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

# URL de conexão da réplica de leitura
DATABASE_URL_REPLICA = (
    os.getenv("DATABASE_URL_REPLICA")
    or (
        f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_REPLICA_HOST}:{DB_PORT}/{DB_NAME}"
        if DB_REPLICA_HOST
        else None
    )
)

# Configurações de Autenticação e Segurança (JWT e Bcrypt)
JWT_SECRET_KEY = (
    os.getenv("AUTH_SECRET")
    or os.getenv("JWT_SECRET_KEY", "troque-esta-chave-por-uma-segura-em-producao")
)
JWT_SECRET_KEY = JWT_SECRET_KEY or "troque-esta-chave-por-uma-segura-em-producao"
JWT_ALGORITHM = "HS256"
JWT_EXPIRACAO_MINUTOS = int(os.getenv("JWT_EXPIRACAO_MINUTOS", "60"))

# Ambiente e política de segurança da aplicação
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV in ("production", "prod")
DEBUG = os.getenv("DEBUG", "false").strip().lower() in ("true", "1", "yes")
NODE_ID = os.getenv("NODE_ID", "").strip() or socket.gethostname()

# TLS e pool de conexões do PostgreSQL (RDS)
DB_SSLMODE = os.getenv(
    "DB_SSLMODE",
    "require" if IS_PRODUCTION else "",
).strip()
DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "5"))
DB_MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "5"))

# Origens permitidas no CORS (separadas por vírgula). Em produção o padrão é vazio.
CORS_ORIGINS = [
    origem.strip()
    for origem in os.getenv(
        "CORS_ORIGINS",
        "" if IS_PRODUCTION else "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origem.strip()
]

# MFA (TOTP), verificação de e-mail e retenção de dados
MFA_ISSUER = os.getenv("MFA_ISSUER", "Folheia")
MFA_TOTP_INTERVALO = int(os.getenv("MFA_TOTP_INTERVALO", "30"))
MFA_TOTP_DIGITOS = int(os.getenv("MFA_TOTP_DIGITOS", "6"))
MFA_TOTP_JANELA = int(os.getenv("MFA_TOTP_JANELA", "1"))
MFA_TOKEN_MINUTOS = int(os.getenv("MFA_TOKEN_MINUTOS", "5"))
EMAIL_VERIFY_TOKEN_MINUTOS = int(os.getenv("EMAIL_VERIFY_TOKEN_MINUTOS", "1440"))
REQUIRE_EMAIL_VERIFICATION = os.getenv(
    "REQUIRE_EMAIL_VERIFICATION", "false"
).strip().lower() in ("true", "1", "yes")
SENHA_MINIMA_CARACTERES = int(os.getenv("SENHA_MINIMA_CARACTERES", "8"))
RETENCAO_CONTA_EXCLUIDA_DIAS = int(os.getenv("RETENCAO_CONTA_EXCLUIDA_DIAS", "30"))
RETENCAO_AUDITORIA_DIAS = int(os.getenv("RETENCAO_AUDITORIA_DIAS", "365"))

# Rate limiting da aplicação (defesa em profundidade; o AWS WAF cobre a borda)
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() in (
    "true",
    "1",
    "yes",
)
RATE_LIMIT_JANELA_SEGUNDOS = int(os.getenv("RATE_LIMIT_JANELA_SEGUNDOS", "60"))
RATE_LIMIT_AUTH = int(os.getenv("RATE_LIMIT_AUTH", "30"))
RATE_LIMIT_REGISTER = int(os.getenv("RATE_LIMIT_REGISTER", "10"))
RATE_LIMIT_SCRAPER = int(os.getenv("RATE_LIMIT_SCRAPER", "20"))
RATE_LIMIT_PADRAO = int(os.getenv("RATE_LIMIT_PADRAO", "120"))

# Endpoint de caos (derrubar Redis Master) nunca deve ficar aberto em produção.
ENABLE_CHAOS_ENDPOINTS = os.getenv(
    "ENABLE_CHAOS_ENDPOINTS", "false"
).strip().lower() in ("true", "1", "yes")

# Configurações do Redis e Sentinel
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
REDIS_USE_SENTINEL = os.getenv("REDIS_USE_SENTINEL", "false").lower() in ("true", "1", "yes")
REDIS_SENTINEL_HOSTS_RAW = os.getenv("REDIS_SENTINEL_HOSTS", "sentinel-1:26379,sentinel-2:26379,sentinel-3:26379")
REDIS_SENTINEL_MASTER_NAME = os.getenv("REDIS_SENTINEL_MASTER_NAME", "mymaster")

# Configurações AWS S3
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
AWS_REGION_S3 = os.getenv("AWS_REGION_S3")
S3_BUCKET_NAME = os.getenv("S3_BUCKET_NAME") or os.getenv("AWS_S3_BUCKET", "folheia-capas")

def parse_sentinel_hosts(hosts_raw: str):
    hosts = []
    for item in hosts_raw.split(","):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            host, port = item.split(":")
            hosts.append((host, int(port)))
        else:
            hosts.append((item, 26379))
    return hosts

REDIS_SENTINEL_HOSTS = parse_sentinel_hosts(REDIS_SENTINEL_HOSTS_RAW)

# Constantes de Domínio e Cache
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PERMISSOES_VALIDAS = {"usuario", "funcionario", "admin"}
BCRYPT_MAX_BYTES = 72

TTL_LIVRO = 3600            # 1 hora para livros encontrados
TTL_NAO_ENCONTRADO = 60     # 1 minuto para cache de livro não encontrado
