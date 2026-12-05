"""
Classificação de falhas do Folheia segundo os 5 modelos clássicos de
Sistemas Distribuídos (Tanenbaum):

1. Falha de parada (Crash)
2. Falha de omissão (Recebimento / Envio)
3. Falha de temporização (Timing)
4. Falha de resposta (Valor / Transição de estado)
5. Falha arbitrária (Bizantina)
"""

import json
from typing import Optional

import requests
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    ReadOnlyError as RedisReadOnlyError,
    TimeoutError as RedisTimeoutError,
)
from redis.sentinel import MasterNotFoundError
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    TimeoutError as SQLAlchemyTimeoutError,
)


class ErroFolheia(Exception):

    tipo: str = "falha_arbitraria"
    subtipo: Optional[str] = None
    retryable: bool = False

    def __init__(
        self,
        mensagem: str,
        detalhe: Optional[str] = None,
        *,
        retryable: Optional[bool] = None,
    ):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.detalhe = detalhe or mensagem
        if retryable is not None:
            self.retryable = retryable

    def to_dict(self) -> dict:
        return {
            "tipo": self.tipo,
            "subtipo": self.subtipo,
            "retryable": self.retryable,
            "mensagem": self.mensagem,
            "detalhe": self.detalhe,
        }


# 1. FALHA DE PARADA (Crash Failure)
# Para, mas estava funcionando corretamente até parar.
class FalhaParada(ErroFolheia):
    tipo = "falha_de_parada"
    retryable = True



# 2. FALHA DE OMISSÃO (Omission Failure)
# Falha em responder a requisições recebidas (envio ou recebimento).

class FalhaOmissao(ErroFolheia):
    tipo = "falha_de_omissao"
    subtipo = "geral"
    retryable = True


class FalhaOmissaoRecebimento(FalhaOmissao):
    """Falha em receber mensagens recebidas."""

    subtipo = "omissao_de_recebimento"


class FalhaOmissaoEnvio(FalhaOmissao):
    """Falha em enviar mensagens."""

    subtipo = "omissao_de_envio"



# 3. FALHA DE TEMPORIZAÇÃO (Timing Failure)
# A resposta está fora de um intervalo de tempo especificado.

class FalhaTemporizacao(ErroFolheia):
    tipo = "falha_de_temporizacao"
    retryable = True



# 4. FALHA DE RESPOSTA (Response Failure)
# A resposta está incorreta (valor errado ou desvio do fluxo de controle).

class FalhaResposta(ErroFolheia):
    tipo = "falha_de_resposta"
    subtipo = "geral"
    retryable = False


class FalhaValor(FalhaResposta):
    """O valor da resposta está errado."""

    subtipo = "falha_de_valor"


class FalhaTransicaoEstado(FalhaResposta):
    """Desvia do fluxo de controle / estado esperado."""

    subtipo = "falha_de_transicao_de_estado"



# 5. FALHA ARBITRÁRIA (Arbitrary / Byzantine Failure)
# Pode produzir respostas arbitrárias em tempos arbitrários.

class FalhaArbitraria(ErroFolheia):
    tipo = "falha_arbitraria"
    retryable = False


def classificar_erro(exc: Exception) -> ErroFolheia:

    if isinstance(exc, ErroFolheia):
        return exc

    # --- 3. Falha de temporização (Timing) ---
    if isinstance(
        exc,
        (
            requests.exceptions.Timeout,
            RedisTimeoutError,
            SQLAlchemyTimeoutError,
            TimeoutError,
        ),
    ):
        return FalhaTemporizacao(
            "Resposta fora do intervalo de tempo especificado (timeout).",
            str(exc),
        )

    # --- 1. Falha de parada (Crash) ---
    if isinstance(
        exc,
        (
            ConnectionRefusedError,
            MasterNotFoundError,
            OperationalError,
        ),
    ):
        return FalhaParada(
            "Serviço ou nó de infraestrutura indisponível (parada).",
            str(exc),
        )

    # --- 2. Falha de omissão (Recebimento / Envio) ---
    if isinstance(
        exc,
        (
            requests.exceptions.ChunkedEncodingError,
            ConnectionResetError,
            ConnectionAbortedError,
            EOFError,
        ),
    ):
        return FalhaOmissaoRecebimento(
            "Falha ao receber a resposta completa do serviço remoto.",
            str(exc),
        )

    if isinstance(
        exc,
        (
            BrokenPipeError,
            requests.exceptions.ConnectionError,
            RedisConnectionError,
        ),
    ):
        return FalhaOmissaoEnvio(
            "Falha ao enviar/estabelecer comunicação com o serviço de destino.",
            str(exc),
        )

    # --- Erros HTTP classificados pelo status ---
    if isinstance(exc, requests.exceptions.HTTPError):
        status = exc.response.status_code if exc.response is not None else 0
        if status in (408, 429, 504):
            return FalhaTemporizacao(
                f"Falha de temporização/taxa remota (HTTP {status}).",
                str(exc),
            )
        if status in (502, 503):
            return FalhaParada(
                f"Serviço upstream indisponível (HTTP {status}).",
                str(exc),
            )
        if status == 500:
            return FalhaTransicaoEstado(
                "Serviço remoto desviou do fluxo esperado (HTTP 500).",
                str(exc),
                retryable=True,
            )
        if 400 <= status < 500:
            return FalhaValor(
                f"Resposta de erro de valor/contrato do cliente (HTTP {status}).",
                str(exc),
            )
        return FalhaArbitraria(
            f"Código HTTP inesperado recebido ({status}).",
            str(exc),
        )

    # --- 4. Falha de resposta (Transição de estado / Valor) ---
    if isinstance(exc, RedisReadOnlyError):
        return FalhaTransicaoEstado(
            "Tentativa de escrita em nó Redis em modo somente leitura (transição de papel).",
            str(exc),
            retryable=True,
        )

    if isinstance(exc, IntegrityError):
        return FalhaTransicaoEstado(
            "Violação de integridade/estado no banco de dados.",
            str(exc),
            retryable=False,
        )

    if isinstance(exc, (json.JSONDecodeError, ValueError, KeyError, TypeError)):
        return FalhaValor(
            "Valor ou estrutura de dados incorreta/malformada.",
            str(exc),
        )

    # --- 5. Falha arbitrária (comportamento inesperado / não mapeado) ---
    return FalhaArbitraria(
        f"Comportamento arbitrário ou inesperado ({type(exc).__name__}).",
        str(exc),
    )
