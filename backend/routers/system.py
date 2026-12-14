from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from core.config import NODE_ID
from core.database import get_db
from schemas.common import DadosMensagem, StatusConexao
from core.redis_client import redis_client

router = APIRouter(tags=["Sistema"])

@router.get("/testar-conexao", response_model=StatusConexao)
def test_db_connection(db: Session = Depends(get_db)):
    """
    Testa a conectividade com o banco de dados RDS via SQLAlchemy.
    """
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "sucesso",
            "mensagem": "Conectado ao RDS com sucesso!"
        }
    except Exception:
        raise HTTPException(status_code=503, detail="Erro ao se conectar no Banco de dados")

def test_redis_connection():
    try:
        redis_client.ping()
        return {
            "status": "sucesso",
            "mensagem": "Conectado ao Redis com sucesso!"
        }
    except Exception:
        raise HTTPException(status_code=503, detail="Erro ao se conectar ao Redis Client")

@router.get("/live")
def checar_liveness():
    """
    Liveness probe leve para o AWS Application Load Balancer (ALB).
    Retorna 200 imediatamente com o identificador do nó que atendeu a requisição.
    """
    return {
        "status": "ok",
        "node": NODE_ID,
        "service": "catalog-api",
    }


@router.get("/health", response_model=StatusConexao)
def checar_integridade(db: Session = Depends(get_db)):
    test_db_connection(db)
    test_redis_connection()
    return {
        "status": "sucesso",
        "mensagem": "RDS e Redis saudáveis!"
    }

@router.post("/receive-message")
def receive_message(data: DadosMensagem):
    """
    Endpoint para recepção e confirmação de mensagens.
    """
    return {
        "status": "sucess",
        "received": data.mensagem
    }
