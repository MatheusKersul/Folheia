"""Rate limiting distribuído (Redis) com fallback local em memória.

O Redis é a fonte principal para limitar por IP/token entre réplicas da API.
Se o Redis estiver indisponível, a aplicação NÃO fica sem proteção: entra o
fallback de janela deslizante em memória, válido para o processo atual. Em
produção o AWS WAF continua sendo a primeira linha de defesa na borda.
"""
import hashlib
import logging
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from core.config import (
    RATE_LIMIT_AUTH,
    RATE_LIMIT_ENABLED,
    RATE_LIMIT_JANELA_SEGUNDOS,
    RATE_LIMIT_PADRAO,
    RATE_LIMIT_REGISTER,
    RATE_LIMIT_SCRAPER,
)
from core.redis_client import (
    get_redis,
    redis_disponivel,
    registrar_falha_redis,
    registrar_sucesso_redis,
)

logger = logging.getLogger(__name__)

# Regras: (prefixo_da_rota, nome_grupo, max_requisicoes, janela_segundos)
REGRAS = [
    ("/auth/login", "auth_login", RATE_LIMIT_AUTH, RATE_LIMIT_JANELA_SEGUNDOS),
    ("/auth/register", "auth_register", RATE_LIMIT_REGISTER, RATE_LIMIT_JANELA_SEGUNDOS),
    ("/scp/", "scraping", RATE_LIMIT_SCRAPER, RATE_LIMIT_JANELA_SEGUNDOS),
]
REGRA_PADRAO = ("geral", RATE_LIMIT_PADRAO, RATE_LIMIT_JANELA_SEGUNDOS)
ROTAS_ISENTAS = {"/health", "/ready", "/docs", "/openapi.json", "/redoc"}

_hits: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def extrair_ip_cliente(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def resolver_regra(path: str) -> tuple[str, int, int]:
    for prefixo, grupo, limite, janela in REGRAS:
        if path.startswith(prefixo):
            return grupo, limite, janela
    return REGRA_PADRAO


def resetar_rate_limit() -> None:
    """Limpa o estado local (usado em testes e em rotação de processo)."""
    with _lock:
        _hits.clear()


def _aplicar_limite_memoria(chave: str, limite: int, janela: int) -> tuple[bool, int, int]:
    """Janela deslizante em memória; retorna (bloqueado, ttl, restantes)."""
    agora = time.monotonic()
    with _lock:
        fila = _hits[chave]
        while fila and (agora - fila[0]) > janela:
            fila.popleft()

        if len(fila) >= limite:
            ttl = max(1, int(janela - (agora - fila[0])))
            return True, ttl, 0

        fila.append(agora)
        return False, janela, max(0, limite - len(fila))


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Não limita preflight CORS nem healthchecks
        if (
            not RATE_LIMIT_ENABLED
            or request.method == "OPTIONS"
            or request.url.path in ROTAS_ISENTAS
        ):
            return await call_next(request)

        grupo, limite, janela = resolver_regra(request.url.path)
        ip = extrair_ip_cliente(request)
        chave = f"ratelimit:{grupo}:{ip}"

        autorizacao = request.headers.get("authorization")
        if autorizacao:
            impressao = hashlib.sha256(autorizacao.encode("utf-8")).hexdigest()[:24]
            chave = f"{chave}:{impressao}"

        restantes = limite
        try:
            if not redis_disponivel():
                raise ConnectionError("circuito do Redis aberto")
            r = get_redis()
            atual = r.incr(chave)
            if atual == 1:
                r.expire(chave, janela)

            ttl = r.ttl(chave)
            if ttl < 0:  # proteção caso a chave tenha ficado sem TTL
                r.expire(chave, janela)
                ttl = janela

            registrar_sucesso_redis()

            if atual > limite:
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Muitas requisições. Tente novamente em alguns segundos.",
                        "retry_after_segundos": ttl,
                    },
                    headers={
                        "Retry-After": str(ttl),
                        "X-RateLimit-Limit": str(limite),
                        "X-RateLimit-Remaining": "0",
                    },
                )

            restantes = max(0, limite - atual)
        except Exception as err:
            # Fallback local: mantém a proteção mesmo com Redis indisponível.
            registrar_falha_redis()
            bloqueado, ttl, restantes = _aplicar_limite_memoria(chave, limite, janela)
            logger.warning(
                f"[RateLimit] Redis indisponível ({err}); usando fallback local."
            )
            if bloqueado:
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Muitas requisições. Tente novamente em alguns segundos.",
                    },
                    headers={
                        "Retry-After": str(ttl),
                        "X-RateLimit-Limit": str(limite),
                        "X-RateLimit-Remaining": "0",
                    },
                )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limite)
        response.headers["X-RateLimit-Remaining"] = str(restantes)
        return response
