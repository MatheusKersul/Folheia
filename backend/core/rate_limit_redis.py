import logging
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from core.redis_client import get_redis

logger = logging.getLogger(__name__)

# Regras: (prefixo_da_rota, nome_grupo, max_requisicoes, janela_segundos)
REGRAS = [
    ("/auth/login", "auth_login", 30, 60),
    ("/auth/register", "auth_register", 5, 60),
    ("/scp/", "scraping", 15, 60),
]
REGRA_PADRAO = ("geral", 100, 60)
ROTAS_ISENTAS = {"/health", "/ready", "/docs", "/openapi.json"}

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


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Não limita preflight CORS nem healthchecks
        if request.method == "OPTIONS" or request.url.path in ROTAS_ISENTAS:
            return await call_next(request)

        grupo, limite, janela = resolver_regra(request.url.path)
        ip = extrair_ip_cliente(request)
        chave = f"ratelimit:{grupo}:{ip}"

        restantes = limite
        try:
            r = get_redis()
            atual = r.incr(chave)
            if atual == 1:
                r.expire(chave, janela)

            ttl = r.ttl(chave)
            if ttl < 0:  # proteção caso a chave tenha ficado sem TTL
                r.expire(chave, janela)
                ttl = janela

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
            # Fail-open: se o Redis oscilar, não bloqueia o usuário
            logger.warning(f"[RateLimit] Redis indisponível ({err}); liberando requisição.")

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limite)
        response.headers["X-RateLimit-Remaining"] = str(restantes)
        return response