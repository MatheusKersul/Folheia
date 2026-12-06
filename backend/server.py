import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from core.rate_limit_redis import RateLimitMiddleware

from core.config import CORS_ORIGINS, IS_PRODUCTION, JWT_SECRET_KEY
from core.database import SessionLocal
from core.security import ErroAutenticacao, ErroCadastro
from services.auth_service import login_user, register_user
from routers import (
    admin_router,
    auth_router,
    books_router,
    library_router,
    moderation_router,
    profile_router,
    scrap_router,
    system_router,
)

# Inicialização da aplicação FastAPI
app = FastAPI(
    title="API Folheia",
    description="Sistema de busca e comparação de preços de livros com acervo bibliográfico",
    version="1.1.0",
)

# CORS restrito às origens configuradas (nunca "*" com credenciais).
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=bool(CORS_ORIGINS),
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID"],
    expose_headers=["X-Request-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining"],
)

# Rate limiting de aplicação (defesa em profundidade ao AWS WAF).
app.add_middleware(RateLimitMiddleware)


@app.middleware("http")
async def cabecalhos_de_seguranca(request: Request, call_next):
    """Adiciona identificador de correlação e cabeçalhos de segurança HTTP."""
    request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    return response


@app.on_event("startup")
def validar_configuracao_de_producao() -> None:
    """Falha cedo se a aplicação subir em produção com segredo inseguro."""
    if IS_PRODUCTION and JWT_SECRET_KEY == "troque-esta-chave-por-uma-segura-em-producao":
        raise RuntimeError(
            "AUTH_SECRET/JWT_SECRET_KEY precisa ser definido com um valor seguro em produção."
        )


# Inclusão dos roteadores modulares
app.include_router(system_router)
app.include_router(books_router)
app.include_router(auth_router)
app.include_router(scrap_router)
app.include_router(library_router)
app.include_router(profile_router)
app.include_router(moderation_router)
app.include_router(admin_router)


if __name__ == "__main__":
    sessao = SessionLocal()
    try:
        print("Executando teste local do fluxo de autenticação...")
        # Cadastro
        novo = register_user(
            sessao,
            nome="Maria Silva",
            email="maria@exemplo.com",
            senha_plana="minhaSenhaSegura123",
        )
        print("Usuário criado:", novo)

        # Login com as credenciais criadas
        autenticado = login_user(
            sessao,
            email="maria@exemplo.com",
            senha_plana="minhaSenhaSegura123",
        )

        print("Login OK:", autenticado)
    except (ErroCadastro, ErroAutenticacao) as erro:
        print("Resultado/Erro esperado:", erro)
    finally:
        sessao.close()
