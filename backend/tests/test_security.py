"""Testes do PRD de segurança: RBAC/ABAC, MFA, privacidade e moderação."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import core.rate_limit_redis as rate_limit
from core.database import Base, get_db
from core.security import gerar_codigo_totp, gerar_hash_senha
from models.book import Edition
from models.user import User
from server import app


class TestSegurancaAPI(unittest.TestCase):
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

        def override_get_db():
            db = cls.TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        # Isola os testes do Redis externo (usa fallback local em memória, sem alterar chaves reais).
        cls._redis_patches = [
            patch("core.rate_limit_redis.redis_disponivel", return_value=False),
            patch("core.security.redis_disponivel", return_value=False),
        ]
        for p in cls._redis_patches:
            p.start()
        rate_limit.resetar_rate_limit()
        cls.client = TestClient(app)

        with cls.TestSessionLocal() as session:
            session.add(
                Edition(
                    isbn_13="9780000000099",
                    titulo="Livro para Moderação",
                    autor="Autora Teste",
                    editora="Editora Teste",
                )
            )
            session.add(
                User(
                    nome="Admin Teste",
                    email="admin@folheia.test",
                    senha=gerar_hash_senha("adminSegura123"),
                    permissoes="admin",
                    email_verified=True,
                    status="active",
                )
            )
            session.commit()

    @classmethod
    def tearDownClass(cls):
        for p in getattr(cls, "_redis_patches", []):
            p.stop()
        rate_limit.resetar_rate_limit()
        app.dependency_overrides.clear()

    def setUp(self):
        rate_limit.resetar_rate_limit()

    # ------------------------------ helpers ------------------------------
    @staticmethod
    def _auth(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    def _registrar_e_logar(self, nome: str, email: str, senha: str = "senhaSegura123") -> str:
        resposta = self.client.post(
            "/auth/register",
            json={"nome": nome, "email": email, "senha": senha},
        )
        self.assertEqual(resposta.status_code, 201, resposta.text)

        resposta = self.client.post(
            "/auth/login", json={"email": email, "senha": senha}
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        self.assertFalse(resposta.json().get("mfa_required"))
        return resposta.json()["usuario"]["token"]

    def _login_admin(self) -> str:
        resposta = self.client.post(
            "/auth/login",
            json={"email": "admin@folheia.test", "senha": "adminSegura123"},
        )
        self.assertEqual(resposta.status_code, 200, resposta.text)
        return resposta.json()["usuario"]["token"]

    # ------------------------------- RBAC --------------------------------
    def test_01_admin_exige_autenticacao(self):
        self.assertEqual(self.client.get("/admin/telemetria/redis").status_code, 401)
        self.assertEqual(self.client.get("/admin/fontes").status_code, 401)
        self.assertEqual(self.client.get("/admin/denuncias").status_code, 401)

    def test_02_admin_rejeita_usuario_comum(self):
        token = self._registrar_e_logar("Comum", "comum@folheia.test")
        resposta = self.client.get("/admin/fontes", headers=self._auth(token))
        self.assertEqual(resposta.status_code, 403)

    def test_03_admin_pode_gerenciar_fontes(self):
        token = self._login_admin()
        criacao = self.client.post(
            "/admin/fontes",
            json={"nome": "Livraria Teste", "base_url": "https://teste.example", "prioridade": 5},
            headers=self._auth(token),
        )
        self.assertEqual(criacao.status_code, 201, criacao.text)
        fonte_id = criacao.json()["id"]

        listagem = self.client.get("/admin/fontes", headers=self._auth(token))
        self.assertEqual(listagem.status_code, 200)
        self.assertTrue(any(f["id"] == fonte_id for f in listagem.json()["fontes"]))

        atualizacao = self.client.put(
            f"/admin/fontes/{fonte_id}",
            json={"ativo": False, "prioridade": 1},
            headers=self._auth(token),
        )
        self.assertEqual(atualizacao.status_code, 200, atualizacao.text)
        self.assertFalse(atualizacao.json()["ativo"])

        remocao = self.client.delete(
            f"/admin/fontes/{fonte_id}", headers=self._auth(token)
        )
        self.assertEqual(remocao.status_code, 204)

    def test_04_moderacao_fluxo_completo(self):
        token_usuario = self._registrar_e_logar("Denunciante", "denunciante@folheia.test")
        token_admin = self._login_admin()

        with self.TestSessionLocal() as session:
            edition_id = session.query(Edition).filter_by(isbn_13="9780000000099").one().id

        denuncia = self.client.post(
            "/denuncias",
            json={
                "entidade": "edition",
                "entidade_id": edition_id,
                "motivo": "preco_incorreto",
                "descricao": "O preço exibido está desatualizado.",
            },
            headers=self._auth(token_usuario),
        )
        self.assertEqual(denuncia.status_code, 201, denuncia.text)
        denuncia_id = denuncia.json()["id"]

        listagem = self.client.get(
            "/admin/denuncias?status=aberto", headers=self._auth(token_admin)
        )
        self.assertEqual(listagem.status_code, 200)
        self.assertTrue(any(d["id"] == denuncia_id for d in listagem.json()["denuncias"]))

        resolucao = self.client.patch(
            f"/admin/denuncias/{denuncia_id}",
            json={"status": "resolvido", "decisao": "Preço corrigido no catálogo."},
            headers=self._auth(token_admin),
        )
        self.assertEqual(resolucao.status_code, 200, resolucao.text)
        self.assertEqual(resolucao.json()["status"], "resolvido")

        auditoria = self.client.get(
            "/admin/auditoria?acao=admin.denuncia.resolvida",
            headers=self._auth(token_admin),
        )
        self.assertEqual(auditoria.status_code, 200)
        self.assertTrue(auditoria.json()["registros"])

    # -------------------------- Privacidade -----------------------------
    def test_05_perfil_consentimentos_e_exportacao(self):
        token = self._registrar_e_logar("Titular", "titular@folheia.test")

        perfil = self.client.get("/perfil", headers=self._auth(token))
        self.assertEqual(perfil.status_code, 200)
        self.assertEqual(perfil.json()["email"], "titular@folheia.test")
        self.assertTrue(perfil.json()["consentimentos"])

        consentimento = self.client.put(
            "/perfil/consentimentos",
            json={"consentimentos": {"alertas_preco": True}},
            headers=self._auth(token),
        )
        self.assertEqual(consentimento.status_code, 200, consentimento.text)
        alertas = next(
            item
            for item in consentimento.json()["consentimentos"]
            if item["finalidade"] == "alertas_preco"
        )
        self.assertTrue(alertas["concedido"])

        exportacao = self.client.get(
            "/perfil/exportar?formato=json", headers=self._auth(token)
        )
        self.assertEqual(exportacao.status_code, 200)
        self.assertEqual(exportacao.json()["perfil"]["email"], "titular@folheia.test")

        csv = self.client.get(
            "/perfil/exportar?formato=csv", headers=self._auth(token)
        )
        self.assertEqual(csv.status_code, 200)
        self.assertIn("text/csv", csv.headers["content-type"])
        self.assertIn("titular@folheia.test", csv.text)

    def test_06_exclusao_anonimiza_e_invalida_sessao(self):
        token = self._registrar_e_logar("Excluir", "excluir@folheia.test")

        exclusao = self.client.request(
            "DELETE",
            "/perfil",
            json={"confirmacao": "EXCLUIR", "senha": "senhaSegura123"},
            headers=self._auth(token),
        )
        self.assertEqual(exclusao.status_code, 200, exclusao.text)
        self.assertTrue(exclusao.json()["anonimizado"])

        # O token anterior deixa de autenticar porque a conta não está ativa.
        self.assertEqual(
            self.client.get("/perfil", headers=self._auth(token)).status_code, 401
        )

        # Login com as credenciais originais também falha.
        login = self.client.post(
            "/auth/login",
            json={"email": "excluir@folheia.test", "senha": "senhaSegura123"},
        )
        self.assertEqual(login.status_code, 401)

        with self.TestSessionLocal() as session:
            usuario = (
                session.query(User)
                .filter(User.email.like("excluido+%@anonimo.local"))
                .order_by(User.id.desc())
                .first()
            )
            self.assertIsNotNone(usuario)
            self.assertEqual(usuario.status, "deleted")
            self.assertEqual(usuario.nome, "Usuário excluído")

    # ------------------------------- MFA --------------------------------
    def test_07_mfa_setup_login_e_verify(self):
        token = self._registrar_e_logar("MFA", "mfa@folheia.test")

        setup = self.client.post("/auth/mfa/setup", headers=self._auth(token))
        self.assertEqual(setup.status_code, 200, setup.text)
        segredo = setup.json()["segredo"]
        self.assertIn("otpauth://", setup.json()["otpauth_uri"])

        codigo = gerar_codigo_totp(segredo)
        habilitar = self.client.post(
            "/auth/mfa/enable",
            json={"codigo": codigo},
            headers=self._auth(token),
        )
        self.assertEqual(habilitar.status_code, 200, habilitar.text)

        login = self.client.post(
            "/auth/login",
            json={"email": "mfa@folheia.test", "senha": "senhaSegura123"},
        )
        self.assertEqual(login.status_code, 200, login.text)
        self.assertTrue(login.json()["mfa_required"])
        self.assertNotIn("token", login.json().get("usuario", {}))

        verify = self.client.post(
            "/auth/mfa/verify",
            json={"mfa_token": login.json()["mfa_token"], "codigo": gerar_codigo_totp(segredo)},
        )
        self.assertEqual(verify.status_code, 200, verify.text)
        token_final = verify.json()["usuario"]["token"]

        me = self.client.get("/auth/me", headers=self._auth(token_final))
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.json()["usuario"]["MFAHabilitado"])

    def test_08_mfa_rejeita_codigo_invalido(self):
        token = self._registrar_e_logar("MFA2", "mfa2@folheia.test")
        setup = self.client.post("/auth/mfa/setup", headers=self._auth(token))
        segredo = setup.json()["segredo"]

        resposta = self.client.post(
            "/auth/mfa/enable",
            json={"codigo": "000000"},
            headers=self._auth(token),
        )
        self.assertEqual(resposta.status_code, 400)
        self.assertNotEqual(segredo, "")

    # --------------------------- Rate limit -----------------------------
    def test_09_rate_limit_em_auth(self):
        regras_originais = list(rate_limit.REGRAS)
        regra_padrao_original = rate_limit.REGRA_PADRAO

        rate_limit.REGRAS = [("/auth/login", "teste_login", 2, 60)]
        rate_limit.REGRA_PADRAO = ("teste_geral", 100, 60)
        rate_limit.resetar_rate_limit()
        try:
            for _ in range(2):
                resposta = self.client.post(
                    "/auth/login",
                    json={"email": "ninguem@folheia.test", "senha": "senhaErrada123"},
                )
                self.assertEqual(resposta.status_code, 401)

            bloqueada = self.client.post(
                "/auth/login",
                json={"email": "ninguem@folheia.test", "senha": "senhaErrada123"},
            )
            self.assertEqual(bloqueada.status_code, 429)
            self.assertIn("Retry-After", bloqueada.headers)
        finally:
            rate_limit.REGRAS = regras_originais
            rate_limit.REGRA_PADRAO = regra_padrao_original
            rate_limit.resetar_rate_limit()


if __name__ == "__main__":
    unittest.main()
