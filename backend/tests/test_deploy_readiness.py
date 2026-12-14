import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient

import core.rate_limit_redis as rate_limit
from core.database import _criar_engine
from server import app
from services.scraper_client import _obter_timeout_scraper
from services.service_discovery import ServiceDiscovery


class TestProntidaoDeployAWS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._redis_patches = [
            patch("core.rate_limit_redis.redis_disponivel", return_value=False),
            patch("core.security.redis_disponivel", return_value=False),
            patch("services.book_service.redis_disponivel", return_value=False),
        ]
        for p in cls._redis_patches:
            p.start()
        rate_limit.resetar_rate_limit()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        for p in getattr(cls, "_redis_patches", []):
            p.stop()
        rate_limit.resetar_rate_limit()

    def test_liveness_funciona_com_e_sem_prefixo_api_e_retorna_node(self):
        direto = self.client.get("/live")
        self.assertEqual(direto.status_code, 200)
        self.assertEqual(direto.json()["status"], "ok")
        self.assertIn("node", direto.json())
        self.assertIn("x-served-by", direto.headers)

        via_alb = self.client.get("/api/live")
        self.assertEqual(via_alb.status_code, 200)
        self.assertEqual(via_alb.json()["status"], "ok")
        self.assertEqual(via_alb.json()["node"], direto.json()["node"])
        self.assertEqual(via_alb.headers["x-served-by"], direto.headers["x-served-by"])

    def test_prefixo_api_funciona_para_rotas_normais(self):
        resp = self.client.post("/api/receive-message", json={"mensagem": "via-alb"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["received"], "via-alb")

    def test_live_e_isento_de_rate_limit(self):
        self.assertIn("/live", rate_limit.ROTAS_ISENTAS)

    @patch("services.service_discovery.boto3.client")
    def test_service_discovery_prefere_env_e_usa_imdsv2_em_producao(self, mock_boto):
        mock_sd = MagicMock()
        mock_sd.register_instance.return_value = {"OperationId": "op-1"}
        mock_boto.return_value = mock_sd

        sd = ServiceDiscovery()

        with patch.dict(
            os.environ,
            {
                "SERVICE_ADVERTISE_IP": "172.31.10.11",
                "SERVICE_INSTANCE_ID": "scraper-amazon-back-1",
            },
            clear=False,
        ):
            inst_id = sd.register_instance("srv-123", 8003)

        self.assertEqual(inst_id, "scraper-amazon-back-1")
        mock_sd.register_instance.assert_called_once_with(
            ServiceId="srv-123",
            InstanceId="scraper-amazon-back-1",
            Attributes={
                "AWS_INSTANCE_IPV4": "172.31.10.11",
                "AWS_INSTANCE_PORT": "8003",
            },
        )

    @patch("services.service_discovery.boto3.client")
    def test_service_discovery_consulta_imdsv2_quando_sem_env(self, mock_boto):
        mock_boto.return_value = MagicMock()
        sd = ServiceDiscovery()

        def fake_imds(path: str):
            return {"local-ipv4": "172.31.22.33", "instance-id": "i-0abc123"}.get(path)

        with patch.dict(
            os.environ,
            {
                "SERVICE_ADVERTISE_IP": "",
                "SERVICE_INSTANCE_ID": "",
                "AWS_USE_EC2_METADATA": "true",
            },
            clear=False,
        ):
            with patch.object(sd, "_get_ec2_metadata", side_effect=fake_imds):
                self.assertEqual(sd._resolve_advertise_ip(), "172.31.22.33")
                self.assertEqual(sd._resolve_instance_id(None), "service-i-0abc123")

    def test_scraper_timeout_respeita_variavel_de_ambiente(self):
        with patch.dict(os.environ, {"SCRAPER_CONNECT_TIMEOUT": ""}, clear=False):
            self.assertEqual(_obter_timeout_scraper(), 120)
        with patch.dict(os.environ, {"SCRAPER_CONNECT_TIMEOUT": "3"}, clear=False):
            self.assertEqual(_obter_timeout_scraper(), (3.0, 120))

    def test_criar_engine_aplica_sslmode_apenas_em_postgres(self):
        with patch("core.database.create_engine") as mock_create:
            with patch("core.database.DB_SSLMODE", "require"):
                _criar_engine(
                    "postgresql://u:p@host:5432/db",
                    pool_size=5,
                    max_overflow=5,
                )
        _, kwargs = mock_create.call_args
        self.assertEqual(kwargs["connect_args"], {"sslmode": "require"})
        self.assertEqual(kwargs["pool_size"], 5)
        self.assertEqual(kwargs["max_overflow"], 5)

        with patch("core.database.create_engine") as mock_create:
            with patch("core.database.DB_SSLMODE", "require"):
                _criar_engine("sqlite:///:memory:", pool_size=5, max_overflow=5)
        _, kwargs_sqlite = mock_create.call_args
        self.assertNotIn("connect_args", kwargs_sqlite)
        self.assertNotIn("pool_size", kwargs_sqlite)


if __name__ == "__main__":
    unittest.main()
