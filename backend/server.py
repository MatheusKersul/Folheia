from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from core.rate_limit_redis import RateLimitMiddleware

from core.database import SessionLocal, get_db
from core.security import ErroCadastro, ErroAutenticacao
from services.auth_service import register_user, login_user
from routers import (
    auth_router,
    books_router,
    system_router,
    scrap_router,
    library_router,
    admin_router,
)

# Inicialização da aplicação FastAPI
app = FastAPI(
    title="API Folheia",
    description="Sistema de busca e comparação de preços de livros com acervo bibliográfico",
    version="1.0.0",
)

# Configuração de CORS (Cross-Origin Resource Sharing)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configurar origens específicas em produção
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Inclusão dos roteadores modulares
app.include_router(system_router)
app.include_router(books_router)
app.include_router(auth_router)
app.include_router(scrap_router)
app.include_router(library_router)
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
