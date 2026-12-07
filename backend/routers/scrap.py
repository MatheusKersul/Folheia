import re
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from core.audit import registrar_auditoria
from core.database import get_db
from core.deps import get_current_admin, get_current_user
from core.redis_client import redis_client
from models.user import User
from schemas.scrap import ScrapeStatusResponse
from services.queue_service import QueueService

router = APIRouter(prefix="/scp", tags=["Scrapper"])
queue_service = QueueService()

class ScrapeRequest(BaseModel):
    isbn: str = Field(..., description="ISBN-10 ou ISBN-13 do livro", example="9788594540188")
    scp: str = Field("amazon", description="Identificador do scraper a utilizar (ex: amazon, mercadolivre)")
    prioridade: bool = Field(False, description="Se deve furar a fila normal")

class ScrapeResponse(BaseModel):
    status: str
    mensagem: str
    isbn: str
    scp: str
    tarefas_na_fila: Optional[int] = None

def normalizar_isbn(isbn: str) -> str:
    limpo = re.sub(r"[\s-]", "", isbn).upper()
    if len(limpo) not in (10, 13):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"ISBN inválido: '{isbn}'. Deve conter 10 ou 13 dígitos."
        )
    return limpo

@router.post("/enfileirar", response_model=ScrapeResponse, status_code=status.HTTP_202_ACCEPTED)
async def enfileirar_scraping(
    requisicao: ScrapeRequest,
    usuario: User = Depends(get_current_user),
):
    """
    Recebe um ISBN e enfileira para os workers processarem em segundo plano.
    - Exige usuário autenticado; ``prioridade=True`` é restrita a administradores.
    - Se o ISBN já estiver sob processamento (lock ativo), avisa sem duplicar trabalho.
    - Retorna HTTP 202 imediatamente sem prender a conexão.
    """
    if requisicao.prioridade and (usuario.permissoes or "usuario").strip().lower() != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas administradores podem enfileirar com prioridade.",
        )

    isbn_limpo = normalizar_isbn(requisicao.isbn)
    ja_na_fila = queue_service.check_chave_temp(isbn_limpo)
    em_processamento = queue_service.lock_ativo(isbn_limpo)
    ja_processado = queue_service.existe_resultado(isbn_limpo)

    if ja_processado:
        return ScrapeResponse(
            status="concluido",
            mensagem=f"O ISBN {isbn_limpo} já foi pesquisado anteriormente e está salvo na memória",
            isbn=isbn_limpo,
            scp=requisicao.scp,
        )

    # 1. Verifica se já existe um worker com lock ativo processando esse ISBN

    if ja_na_fila or em_processamento:
        return ScrapeResponse(
            status="em_andamento",
            mensagem=f"O ISBN {isbn_limpo} já está sendo processado por um scraper.",
            isbn=isbn_limpo,
            scp=requisicao.scp,
            tarefas_na_fila=queue_service.tamanho_fila()
        )
    
    queue_service.add_chave_temp(isbn_limpo)

    # 2. Enfileira a tarefa via LPUSH / RPUSH conforme prioridade
    posicao = queue_service.enfileirar_scrape(
        isbn=isbn_limpo,
        scp=requisicao.scp,
        prioridade=requisicao.prioridade
    )
    return ScrapeResponse(
        status="enfileirado",
        mensagem="Tarefa enviada para a fila de scraping com sucesso.",
        isbn=isbn_limpo,
        scp=requisicao.scp,
        tarefas_na_fila=posicao
    )

@router.get("/status/{isbn}",
            response_model = ScrapeStatusResponse,
            summary="Consulta o status e resultado do scraping",
            description="Verifica se o scrapping do isbn está em andamento ou retorna as ofertas capturadas"
            )
async def status_scraping(
    isbn: str,
    usuario: User = Depends(get_current_user),
):
    """
    Verifica se um ISBN específico está atualmente sendo processado por algum worker.
    """
    isbn_limpo = normalizar_isbn(isbn)
    em_processamento = queue_service.lock_ativo(isbn_limpo)
    resultado_redis = queue_service.obter_resultado(isbn_limpo)

    if em_processamento:
        status_atual = "em_processamento"
    elif resultado_redis is not None:
        status_atual = "concluido"
    elif queue_service.check_chave_temp(isbn_limpo):
        status_atual = "aguardando na fila"
    else:
        status_atual = "não encontrado"

    ofertas_salvas = resultado_redis or []

    return ScrapeStatusResponse(
        isbn=isbn_limpo,
        status=status_atual,
        em_processamento=em_processamento,
        ofertas=ofertas_salvas
    )

@router.get("/fila/tamanho")
async def tamanho_fila(admin: User = Depends(get_current_admin)):
    """
    Retorna a quantidade de tarefas pendentes na fila do Redis.
    """
    return {
        "fila": queue_service.queue_key,
        "total_pendentes": queue_service.tamanho_fila()
    }

lista_isbns = [
    '978-8581052755',
    '978-8581050454',
    '978-8535914849',
    '978-6555110296',
    '978-8532529954',
    '978-8581052434',
    '978-8576574408',
    '978-8576574415',
    '978-6586064155',
    '978-8556512000'
]

@router.get("/fila/teste", summary="Executa teste em lote enfileirando livros populares")
async def executar_teste(
    request: Request,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """
    Rota administrativa de teste para simular carga e enfileirar uma lista de ISBNs populares.
    Retorna o status de cada livro (enfileirado, já em cache ou em andamento).
    """
    resultados = []
    for item in lista_isbns:
        req = ScrapeRequest(isbn=item, scp="amazon", prioridade=False)
        resposta = await enfileirar_scraping(req, usuario=admin)
        resultados.append({
            "isbn": resposta.isbn,
            "status": resposta.status,
            "mensagem": resposta.mensagem
        })
    registrar_auditoria(
        db,
        "admin.scp.teste_lote",
        usuario_id=admin.id,
        request=request,
        detalhes={"total_enviados": len(lista_isbns)},
    )
    db.commit()
    return {
        "mensagem": "Teste em lote processado com sucesso.",
        "total_enviados": len(lista_isbns),
        "tamanho_atual_fila": queue_service.tamanho_fila(),
        "resultados": resultados
    }

@router.post("/chaves/deletar_chaves")
def excluir_chaves_cache(
    request: Request,
    admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    removidas = 0
    for item in lista_isbns:
        chave = queue_service._chave_resultado(normalizar_isbn(item))
        removidas += int(redis_client.delete(chave))
    if removidas == 0:
        raise HTTPException(status_code=404, detail="Chave não encontrada no Redis.")
    registrar_auditoria(
        db,
        "admin.scp.chaves_excluidas",
        usuario_id=admin.id,
        request=request,
        detalhes={"removidas": removidas},
    )
    db.commit()
    return {
        "status": "sucesso",
        "mensagem": "chaves de teste excluidas com sucesso",
        "removidas": removidas,
    }