"""Testes automatizados de tolerância a falhas do Folheia.

Cobre:
- Classificação dos 5 modelos de falha (Tanenbaum) em core/errors.py;
- Retry com backoff exponencial, promoção de retries, DLQ e locks em QueueService;
- Failover entre instâncias e classificação de erros no ScraperClient;
- Tratamento de falhas transitórias e permanentes em worker.py e catalog_worker.py;
- Circuit breaker do Redis, fallback em memória do rate limit, degradação graciosa
  de book_service/replica_fallback e respostas 200/503 de /health.

Todos os testes rodam totalmente isolados em memória (sem tocar no Redis/RDS real).
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import requests
from fastapi.testclient import TestClient
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    ReadOnlyError as RedisReadOnlyError,
    TimeoutError as RedisTimeoutError,
)
from redis.sentinel import MasterNotFoundError
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import catalog_worker
import core.rate_limit_redis as rate_limit
import database.replica_fallback as replica_fallback
import worker
from core.redis_client import (
    redis_disponivel,
    registrar_falha_redis,
    registrar_sucesso_redis,
)
from core.database import Base, get_db
from core.errors import (
    FalhaArbitraria,
    FalhaOmissaoEnvio,
    FalhaOmissaoRecebimento,
    FalhaParada,
    FalhaTemporizacao,
    FalhaTransicaoEstado,
    FalhaValor,
    classificar_erro,
)
from models.book import Edition
from server import app
from services.book_service import buscar_livro_com_cache
from services.queue_service import QueueService
from services.scraper_client import ScraperClient


class FakeRedis:
    """Implementação mínima em memória das operações Redis usadas nos testes."""

    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.ttls: dict[str, float] = {}
        self.lists: dict[str, list[str]] = {}
        self.sets: dict[str, set[str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.hashes: dict[str, dict[str, str]] = {}

    def ping(self) -> bool:
        return True

    def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.kv:
            return False
        self.kv[key] = str(value)
        if ex is not None:
            self.ttls[key] = time.time() + ex
        return True

    def get(self, key: str) -> str | None:
        return self.kv.get(key)

    def delete(self, *keys: str) -> int:
        removidos = 0
        for key in keys:
            if key in self.kv:
                del self.kv[key]
                self.ttls.pop(key, None)
                removidos += 1
        return removidos

    def exists(self, key: str) -> int:
        return 1 if key in self.kv else 0

    def incr(self, key: str) -> int:
        atual = int(self.kv.get(key, "0")) + 1
        self.kv[key] = str(atual)
        return atual

    def expire(self, key: str, seconds: int) -> bool:
        if key in self.kv:
            self.ttls[key] = time.time() + seconds
            return True
        return False

    def ttl(self, key: str) -> int:
        if key not in self.kv:
            return -2
        expira = self.ttls.get(key)
        if expira is None:
            return -1
        return max(1, int(expira - time.time()))

    def lpush(self, key: str, value: str) -> int:
        self.lists.setdefault(key, []).insert(0, value)
        return len(self.lists[key])

    def rpush(self, key: str, value: str) -> int:
        self.lists.setdefault(key, []).append(value)
        return len(self.lists[key])

    def llen(self, key: str) -> int:
        return len(self.lists.get(key, []))

    def lrange(self, key: str, start: int, end: int) -> list[str]:
        itens = self.lists.get(key, [])
        if end == -1:
            return itens[start:]
        return itens[start : end + 1]

    def ltrim(self, key: str, start: int, end: int) -> None:
        if key in self.lists:
            self.lists[key] = self.lists[key][start : end + 1]

    def sadd(self, key: str, value: str) -> int:
        conjunto = self.sets.setdefault(key, set())
        antes = len(conjunto)
        conjunto.add(value)
        return len(conjunto) - antes

    def sismember(self, key: str, value: str) -> bool:
        return value in self.sets.get(key, set())

    def srem(self, key: str, value: str) -> int:
        conjunto = self.sets.get(key, set())
        if value in conjunto:
            conjunto.remove(value)
            return 1
        return 0

    def zadd(self, key: str, mapping: dict[str, float]) -> int:
        zset = self.zsets.setdefault(key, {})
        for membro, score in mapping.items():
            zset[membro] = float(score)
        return len(mapping)

    def zrangebyscore(self, key: str, min_score, max_score) -> list[str]:
        zset = self.zsets.get(key, {})
        low = float("-inf") if min_score == "-inf" else float(min_score)
        high = float("inf") if max_score == "+inf" else float(max_score)
        pares = [(m, s) for m, s in zset.items() if low <= s <= high]
        pares.sort(key=lambda item: item[1])
        return [m for m, _ in pares]

    def zrem(self, key: str, member: str) -> int:
        zset = self.zsets.get(key, {})
        if member in zset:
            del zset[member]
            return 1
        return 0

    def hset(self, key: str, mapping: dict[str, str]) -> int:
        self.hashes.setdefault(key, {}).update(mapping)
        return len(mapping)

    def wait(self, numreplicas: int, timeout: int) -> int:
        return numreplicas


def _http_error(status_code: int) -> requests.exceptions.HTTPError:
    response = requests.Response()
    response.status_code = status_code
    return requests.exceptions.HTTPError(f"HTTP {status_code}", response=response)


class TestClassificacaoFalhas(unittest.TestCase):
    def test_01_falha_de_parada(self):
        for exc in (
            ConnectionRefusedError("recusada"),
            MasterNotFoundError("sem master"),
            OperationalError("SELECT 1", {}, Exception("db down")),
            _http_error(502),
            _http_error(503),
        ):
            erro = classificar_erro(exc)
            self.assertIsInstance(erro, FalhaParada)
            self.assertEqual(erro.tipo, "falha_de_parada")
            self.assertTrue(erro.retryable)

    def test_02_falha_de_omissao_recebimento_e_envio(self):
        for exc in (
            requests.exceptions.ChunkedEncodingError("truncado"),
            ConnectionResetError("reset"),
            EOFError("eof"),
        ):
            erro = classificar_erro(exc)
            self.assertIsInstance(erro, FalhaOmissaoRecebimento)
            self.assertEqual(erro.tipo, "falha_de_omissao")
            self.assertEqual(erro.subtipo, "omissao_de_recebimento")
            self.assertTrue(erro.retryable)

        for exc in (
            BrokenPipeError("pipe"),
            requests.exceptions.ConnectionError("conn"),
            RedisConnectionError("redis conn"),
        ):
            erro = classificar_erro(exc)
            self.assertIsInstance(erro, FalhaOmissaoEnvio)
            self.assertEqual(erro.subtipo, "omissao_de_envio")
            self.assertTrue(erro.retryable)

    def test_03_falha_de_temporizacao(self):
        for exc in (
            TimeoutError("timeout"),
            RedisTimeoutError("redis timeout"),
            requests.exceptions.Timeout("http timeout"),
            _http_error(408),
            _http_error(429),
            _http_error(504),
        ):
            erro = classificar_erro(exc)
            self.assertIsInstance(erro, FalhaTemporizacao)
            self.assertEqual(erro.tipo, "falha_de_temporizacao")
            self.assertTrue(erro.retryable)

    def test_04_falha_de_resposta_valor_e_transicao(self):
        for exc in (
            ValueError("invalido"),
            json.JSONDecodeError("bad json", "{", 1),
            _http_error(400),
            _http_error(404),
        ):
            erro = classificar_erro(exc)
            self.assertIsInstance(erro, FalhaValor)
            self.assertFalse(erro.retryable)

        erro_readonly = classificar_erro(RedisReadOnlyError("READONLY"))
        self.assertIsInstance(erro_readonly, FalhaTransicaoEstado)
        self.assertTrue(erro_readonly.retryable)

        erro_http500 = classificar_erro(_http_error(500))
        self.assertIsInstance(erro_http500, FalhaTransicaoEstado)
        self.assertTrue(erro_http500.retryable)

        erro_integrity = classificar_erro(
            IntegrityError("INSERT", {}, Exception("duplicate key"))
        )
        self.assertIsInstance(erro_integrity, FalhaTransicaoEstado)
        self.assertFalse(erro_integrity.retryable)

    def test_05_falha_arbitraria_e_serializacao(self):
        erro = classificar_erro(RuntimeError("estado inesperado"))
        self.assertIsInstance(erro, FalhaArbitraria)
        self.assertFalse(erro.retryable)
        dados = erro.to_dict()
        self.assertEqual(dados["tipo"], "falha_arbitraria")
        self.assertIn("detalhe", dados)


class TestQueueServiceRetryDLQ(unittest.TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        self.queue = QueueService(client=self.fake_redis)

    def test_01_backoff_exponencial_e_estouro_para_dlq(self):
        tarefa = {"isbn": "9788535902778", "tentativas": 0, "max_tentativas": 3}
        erro = FalhaTemporizacao("timeout")

        with patch("services.queue_service.time.time", return_value=1000.0):
            destino_1 = self.queue.agendar_retry(tarefa, erro, base_backoff_s=5)
            self.assertEqual(destino_1, "retry")
            itens = self.fake_redis.zsets["queue:scrape:retry"]
            self.assertEqual(len(itens), 1)
            payload_1, score_1 = next(iter(itens.items()))
            self.assertEqual(score_1, 1005.0)
            tarefa_1 = json.loads(payload_1)
            self.assertEqual(tarefa_1["tentativas"], 1)
            self.assertEqual(tarefa_1["tipo_erro"], "falha_de_temporizacao")

            destino_2 = self.queue.agendar_retry(tarefa_1, erro, base_backoff_s=5)
            self.assertEqual(destino_2, "retry")
            # Backoff da 2a tentativa = 5 * 2^1 = 10s
            self.assertIn(1010.0, self.fake_redis.zsets["queue:scrape:retry"].values())

            tarefa_3 = {**tarefa, "tentativas": 3, "max_tentativas": 3}
            destino_dlq = self.queue.agendar_retry(tarefa_3, erro, base_backoff_s=5)
            self.assertEqual(destino_dlq, "dlq")
            self.assertEqual(self.fake_redis.llen("queue:scrape:dlq"), 1)

    def test_02_erro_nao_retentavel_vai_direto_para_dlq(self):
        tarefa = {"isbn": "9788535902778", "tentativas": 0, "max_tentativas": 3}
        destino = self.queue.agendar_retry(tarefa, FalhaValor("json invalido"))
        self.assertEqual(destino, "dlq")
        self.assertEqual(self.fake_redis.llen("queue:scrape:dlq"), 1)
        self.assertEqual(len(self.fake_redis.zsets.get("queue:scrape:retry", {})), 0)

    def test_03_promover_retries_move_apenas_itens_vencidos(self):
        agora = time.time()
        self.fake_redis.zadd(
            "queue:scrape:retry",
            {
                json.dumps({"isbn": "pronto"}): agora - 2,
                json.dumps({"isbn": "futuro"}): agora + 60,
            },
        )
        movidas = self.queue.promover_retries_prontos("queue:scrape")
        self.assertEqual(movidas, 1)
        self.assertEqual(self.fake_redis.llen("queue:scrape"), 1)
        self.assertEqual(len(self.fake_redis.zsets["queue:scrape:retry"]), 1)
        # Segunda execução imediata não duplica
        self.assertEqual(self.queue.promover_retries_prontos("queue:scrape"), 0)

    def test_04_lock_distribuido_exclusao_mutua(self):
        with self.queue.lock_isbn("9780000000001") as primeiro:
            self.assertTrue(primeiro)
            self.assertTrue(self.queue.lock_ativo("9780000000001"))
            with self.queue.lock_isbn("9780000000001") as concorrente:
                self.assertFalse(concorrente)
        self.assertFalse(self.queue.lock_ativo("9780000000001"))


class TestScraperClientFailover(unittest.TestCase):
    def _client_com_instancias(self, instancias: list[dict]) -> ScraperClient:
        client = ScraperClient.__new__(ScraperClient)
        client.discovery = MagicMock()
        client.discovery.discover_instances.return_value = instancias
        return client

    def test_01_sem_instancias_lanca_falha_parada(self):
        client = self._client_com_instancias([])
        with self.assertRaises(FalhaParada) as ctx:
            client.executar_scraping("9780000000001")
        self.assertTrue(ctx.exception.retryable)

    def test_02_failover_automatico_para_segunda_instancia(self):
        client = self._client_com_instancias(
            [
                {"InstanceId": "i-1", "Attributes": {"AWS_INSTANCE_IPV4": "10.0.0.1", "AWS_INSTANCE_PORT": "8001"}},
                {"InstanceId": "i-2", "Attributes": {"AWS_INSTANCE_IPV4": "10.0.0.2", "AWS_INSTANCE_PORT": "8001"}},
            ]
        )
        resp_ok = MagicMock()
        resp_ok.raise_for_status.return_value = None
        resp_ok.json.return_value = {"ofertas": [{"preco": 49.9}]}

        with patch(
            "services.scraper_client.requests.post",
            side_effect=[requests.exceptions.ConnectionError("instancia 1 caiu"), resp_ok],
        ) as mock_post:
            ofertas = client.executar_scraping("9780000000001")

        self.assertEqual(ofertas, [{"preco": 49.9}])
        self.assertEqual(mock_post.call_count, 2)

    def test_03_todas_instancias_timeout_lanca_temporizacao(self):
        client = self._client_com_instancias(
            [{"InstanceId": "i-1", "Attributes": {"AWS_INSTANCE_IPV4": "10.0.0.1", "AWS_INSTANCE_PORT": "8001"}}]
        )
        with patch(
            "services.scraper_client.requests.post",
            side_effect=requests.exceptions.Timeout("demorou"),
        ):
            with self.assertRaises(FalhaTemporizacao) as ctx:
                client.executar_scraping("9780000000001")
        self.assertTrue(ctx.exception.retryable)

    def test_04_http_400_classificado_como_falha_valor_nao_retentavel(self):
        client = self._client_com_instancias(
            [{"InstanceId": "i-1", "Attributes": {"AWS_INSTANCE_IPV4": "10.0.0.1", "AWS_INSTANCE_PORT": "8001"}}]
        )
        resp_400 = MagicMock()
        resp_400.raise_for_status.side_effect = _http_error(400)
        with patch("services.scraper_client.requests.post", return_value=resp_400):
            with self.assertRaises(FalhaValor) as ctx:
                client.executar_scraping("9780000000001")
        self.assertFalse(ctx.exception.retryable)


class TestWorkersToleranciaFalhas(unittest.TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        self.queue = QueueService(client=self.fake_redis)

    def test_01_worker_agenda_retry_em_timeout_e_libera_lock(self):
        scraper = MagicMock()
        scraper.executar_scraping.side_effect = requests.exceptions.Timeout("timeout")
        tarefa = {"isbn": "9780000000011", "tentativas": 0, "max_tentativas": 3}

        worker.processar_tarefa(self.queue, scraper, tarefa, worker_id="w-1")

        self.assertEqual(len(self.fake_redis.zsets.get("queue:scrape:retry", {})), 1)
        self.assertEqual(self.fake_redis.llen("queue:scrape:dlq"), 0)
        self.assertFalse(self.queue.lock_ativo("9780000000011"))

    def test_02_worker_manda_para_dlq_em_erro_nao_retentavel(self):
        scraper = MagicMock()
        scraper.executar_scraping.side_effect = ValueError("payload corrompido")
        tarefa = {"isbn": "9780000000012", "tentativas": 0, "max_tentativas": 3}

        worker.processar_tarefa(self.queue, scraper, tarefa, worker_id="w-1")

        self.assertEqual(self.fake_redis.llen("queue:scrape:dlq"), 1)
        self.assertEqual(len(self.fake_redis.zsets.get("queue:scrape:retry", {})), 0)

    def test_03_worker_falha_ao_salvar_no_redis_agenda_retry_na_fila_correta(self):
        scraper = MagicMock()
        scraper.executar_scraping.return_value = [{"titulo": "Livro X", "preco": 30.0}]
        tarefa = {"isbn": "9780000000013", "tentativas": 0, "max_tentativas": 3}

        with patch.object(
            self.queue,
            "salvar_resultado",
            side_effect=RedisConnectionError("redis caiu"),
        ):
            worker.processar_tarefa(self.queue, scraper, tarefa, worker_id="w-1")

        # Deve agendar retry na fila de scrape (queue:scrape:retry), nunca levantar NameError
        self.assertEqual(len(self.fake_redis.zsets.get("queue:scrape:retry", {})), 1)

    def test_04_catalog_worker_retry_em_queda_rds_e_dlq_em_integrity_error(self):
        mock_db = MagicMock()
        tarefa = {
            "isbn": "9780000000021",
            "dados": [{"titulo": "Obra Teste", "autor": "Autor"}],
            "tentativas": 0,
            "max_tentativas": 3,
        }

        with patch("catalog_worker.SessionLocal", return_value=mock_db), patch(
            "catalog_worker.salvar_ou_atualizar_edicao_scraped",
            side_effect=OperationalError("INSERT", {}, Exception("rds down")),
        ):
            catalog_worker.processar_ingestao(self.queue, tarefa)

        mock_db.rollback.assert_called_once()
        mock_db.close.assert_called_once()
        self.assertEqual(len(self.fake_redis.zsets.get("queue:catalog:ingest:retry", {})), 1)

        mock_db.reset_mock()
        with patch("catalog_worker.SessionLocal", return_value=mock_db), patch(
            "catalog_worker.salvar_ou_atualizar_edicao_scraped",
            side_effect=IntegrityError("INSERT", {}, Exception("constraint")),
        ):
            catalog_worker.processar_ingestao(self.queue, tarefa)

        mock_db.rollback.assert_called_once()
        self.assertEqual(self.fake_redis.llen("queue:catalog:ingest:dlq"), 1)


class TestCircuitBreakerEFallbacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        cls.TestSessionLocal = sessionmaker(
            autocommit=False, autoflush=False, bind=cls.test_engine
        )
        Base.metadata.create_all(bind=cls.test_engine)

        with cls.TestSessionLocal() as session:
            session.add(
                Edition(
                    isbn_13="9780000000777",
                    titulo="Livro Resiliente",
                    autor="Autora Resiliencia",
                    editora="Editora Teste",
                )
            )
            session.commit()

        def override_get_db():
            db = cls.TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        app.dependency_overrides.clear()

    def setUp(self):
        registrar_sucesso_redis()
        rate_limit.resetar_rate_limit()

    def tearDown(self):
        registrar_sucesso_redis()
        rate_limit.resetar_rate_limit()

    def test_01_circuit_breaker_abre_e_fecha(self):
        self.assertTrue(redis_disponivel())
        registrar_falha_redis()
        self.assertFalse(redis_disponivel())
        registrar_sucesso_redis()
        self.assertTrue(redis_disponivel())

    def test_02_rate_limit_usa_redis_quando_saudavel_e_fallback_quando_cai(self):
        regras_originais = list(rate_limit.REGRAS)
        rate_limit.REGRAS = [("/receive-message", "teste_ft", 2, 60)]
        fake_redis = FakeRedis()
        try:
            # 1) Caminho Redis saudável (via FakeRedis em memória)
            with patch("core.rate_limit_redis.redis_disponivel", return_value=True), patch(
                "core.rate_limit_redis.get_redis", return_value=fake_redis
            ):
                r1 = self.client.post("/receive-message", json={"mensagem": "1"})
                r2 = self.client.post("/receive-message", json={"mensagem": "2"})
                r3 = self.client.post("/receive-message", json={"mensagem": "3"})

            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r3.status_code, 429)
            self.assertEqual(r3.headers.get("X-RateLimit-Remaining"), "0")
            self.assertIn("Retry-After", r3.headers)

            # 2) Queda do Redis: fallback local assume e continua bloqueando com 429
            rate_limit.resetar_rate_limit()
            broken_redis = MagicMock()
            broken_redis.incr.side_effect = RedisConnectionError("redis fora do ar")
            with patch("core.rate_limit_redis.get_redis", return_value=broken_redis):
                f1 = self.client.post("/receive-message", json={"mensagem": "a"})
                f2 = self.client.post("/receive-message", json={"mensagem": "b"})
                f3 = self.client.post("/receive-message", json={"mensagem": "c"})

            self.assertEqual(f1.status_code, 200)
            self.assertEqual(f2.status_code, 200)
            self.assertEqual(f3.status_code, 429)
            self.assertFalse(redis_disponivel())
        finally:
            rate_limit.REGRAS = regras_originais
            rate_limit.resetar_rate_limit()

    def test_03_book_service_degrada_graciosamente_sem_redis(self):
        broken_redis = MagicMock()
        broken_redis.get.side_effect = RedisConnectionError("redis fora")
        broken_redis.set.side_effect = RedisConnectionError("redis fora")

        with self.TestSessionLocal() as db:
            resposta = asyncio.run(
                buscar_livro_com_cache(
                    db=db,
                    termo="Resiliente",
                    tipo="titulo",
                    cache_client=broken_redis,
                )
            )
        self.assertEqual(resposta.isbn, "9780000000777")
        self.assertEqual(resposta.titulo, "Livro Resiliente")

    def test_04_replica_fallback_nao_quebra_sem_redis(self):
        broken_redis = MagicMock()
        broken_redis.set.side_effect = RedisConnectionError("redis fora")
        broken_redis.exists.side_effect = RedisConnectionError("redis fora")

        with patch("database.replica_fallback.redis_client", broken_redis):
            replica_fallback.marcar_escrita_recente(usuario_id=42)
            self.assertFalse(replica_fallback.tem_escrita_recente(usuario_id=42))

    def test_05_health_check_200_e_503_em_falha_redis(self):
        fake_redis = FakeRedis()
        with patch("routers.system.redis_client", fake_redis):
            ok = self.client.get("/health")
        self.assertEqual(ok.status_code, 200)

        broken_redis = MagicMock()
        broken_redis.ping.side_effect = RedisConnectionError("redis indisponivel")
        with patch("routers.system.redis_client", broken_redis):
            falha = self.client.get("/health")
        self.assertEqual(falha.status_code, 503)


if __name__ == "__main__":
    unittest.main()
