import asyncio
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock, patch

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import core.rate_limit_redis as rate_limit
from core.database import Base, get_db, get_db_read
from crud.crud_book import sugerir_livros
from models.book import Edition
from models.user import User
from server import app
from services.book_service import sugerir_livros_com_cache


class _FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}
        self.set_calls: list[tuple[str, int | None]] = []

    def get(self, key: str):
        return self.store.get(key)

    def set(self, key: str, value: str, ex: int | None = None):
        self.store[key] = value
        self.set_calls.append((key, ex))
        return True


class TestAutocompleteLivros(unittest.TestCase):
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
        app.dependency_overrides[get_db_read] = override_get_db

        cls._redis_patches = [
            patch("core.rate_limit_redis.redis_disponivel", return_value=False),
            patch("core.security.redis_disponivel", return_value=False),
            patch("services.book_service.redis_disponivel", return_value=False),
        ]
        for p in cls._redis_patches:
            p.start()
        rate_limit.resetar_rate_limit()
        cls.client = TestClient(app)

        with cls.TestSessionLocal() as session:
            dono = User(
                nome="Leitor Privado",
                email="leitor.privado@folheia.test",
                senha="hash",
                permissoes="usuario",
            )
            session.add(dono)
            session.flush()

            session.add_all(
                [
                    Edition(
                        isbn_13="9788535902778",
                        titulo="Dom Casmurro",
                        autor="Machado de Assis",
                        editora="Companhia das Letras",
                        images_url=None,
                        verificada=True,
                    ),
                    Edition(
                        isbn_13="9788594318602",
                        titulo="Dom Casmurro",
                        autor="Machado de Assis",
                        editora="Principis",
                        images_url="https://cdn.folheia.test/dom-casmurro.jpg",
                        verificada=True,
                    ),
                    Edition(
                        isbn_13="9788595081512",
                        titulo="O Pequeno Príncipe",
                        autor="Antoine de Saint-Exupéry",
                        editora="HarperCollins",
                        images_url="https://cdn.folheia.test/pequeno-principe.jpg",
                        verificada=True,
                    ),
                    Edition(
                        isbn_13="9788535914849",
                        titulo="1984",
                        autor="George Orwell",
                        editora="Companhia das Letras",
                        verificada=True,
                    ),
                    Edition(
                        isbn_13="9788535909555",
                        titulo="Memórias Póstumas de Brás Cubas",
                        autor="Machado de Assis",
                        editora="Companhia das Letras",
                        verificada=True,
                    ),
                    Edition(
                        isbn_13="9780000009999",
                        titulo="Dom Casmurro Anotações Secretas",
                        autor="Usuário Privado",
                        verificada=False,
                        id_usuario_criador=dono.id,
                    ),
                ]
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

    def test_sugestoes_titulo_deduplica_e_prioriza_edicao_com_capa(self):
        resp = self.client.get("/sugestoes-livros?tipo=titulo&termo=dom")
        self.assertEqual(resp.status_code, 200)
        dados = resp.json()
        self.assertEqual(dados["tipo"], "titulo")
        self.assertEqual(len(dados["sugestoes"]), 1)
        self.assertEqual(dados["sugestoes"][0]["titulo"], "Dom Casmurro")
        self.assertEqual(dados["sugestoes"][0]["isbn"], "9788594318602")

    def test_sugestoes_titulo_ignora_acentos_e_tolera_typo(self):
        sem_acento = self.client.get(
            "/sugestoes-livros?tipo=titulo&termo=pequeno+principe"
        )
        self.assertEqual(sem_acento.status_code, 200)
        titulos_sem_acento = [s["titulo"] for s in sem_acento.json()["sugestoes"]]
        self.assertIn("O Pequeno Príncipe", titulos_sem_acento)

        com_typo = self.client.get("/sugestoes-livros?tipo=titulo&termo=dom+casmuro")
        self.assertEqual(com_typo.status_code, 200)
        titulos_typo = [s["titulo"] for s in com_typo.json()["sugestoes"]]
        self.assertIn("Dom Casmurro", titulos_typo)

    def test_nao_vaza_edicoes_privadas(self):
        resp = self.client.get(
            "/sugestoes-livros?tipo=titulo&termo=Anotacoes+Secretas"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["sugestoes"], [])

    def test_sugestoes_autor_deduplica_por_autor(self):
        resp = self.client.get("/sugestoes-livros?tipo=autor&termo=machado")
        self.assertEqual(resp.status_code, 200)
        autores = [s["autor"] for s in resp.json()["sugestoes"]]
        self.assertEqual(autores, ["Machado de Assis"])

    def test_sugestoes_isbn_por_prefixo(self):
        curto = self.client.get("/sugestoes-livros?tipo=isbn&termo=97")
        self.assertEqual(curto.status_code, 200)
        self.assertEqual(curto.json()["sugestoes"], [])

        valido = self.client.get("/sugestoes-livros?tipo=isbn&termo=978-8535")
        self.assertEqual(valido.status_code, 200)
        isbns = [s["isbn"] for s in valido.json()["sugestoes"]]
        self.assertIn("9788535902778", isbns)
        self.assertIn("9788535914849", isbns)
        self.assertNotIn("9780000009999", isbns)

    def test_termo_curto_retorna_vazio_e_tipo_invalido_retorna_400(self):
        curto = self.client.get("/sugestoes-livros?tipo=titulo&termo=d")
        self.assertEqual(curto.status_code, 200)
        self.assertEqual(curto.json()["sugestoes"], [])

        invalido = self.client.get("/sugestoes-livros?tipo=editora&termo=companhia")
        self.assertEqual(invalido.status_code, 400)

    def test_caminho_postgresql_usa_pg_trgm_e_f_unaccent(self):
        db_mock = MagicMock()
        db_mock.get_bind.return_value.dialect.name = "postgresql"
        db_mock.begin_nested.return_value = nullcontext()
        db_mock.execute.return_value.mappings.return_value.all.return_value = [
            {
                "isbn_13": "9788594318602",
                "titulo": "Dom Casmurro",
                "autor": "Machado de Assis",
                "editora": "Principis",
                "images_url": "https://cdn.folheia.test/dom.jpg",
            }
        ]

        itens = sugerir_livros(db_mock, tipo="titulo", termo="dom casmuro", limite=5)
        self.assertEqual(len(itens), 1)
        self.assertEqual(itens[0]["titulo"], "Dom Casmurro")

        sql_executado = str(db_mock.execute.call_args[0][0])
        self.assertIn("public.f_unaccent", sql_executado)
        self.assertIn("word_similarity", sql_executado)
        self.assertIn("<%", sql_executado)

    def test_caminho_postgresql_faz_fallback_se_pg_trgm_nao_estiver_migrado(self):
        with self.TestSessionLocal() as session:
            execute_original = session.execute

            def execute_falha_no_trgm(statement, *args, **kwargs):
                if "f_unaccent" in str(statement):
                    raise OperationalError(
                        "stmt", {}, Exception("function f_unaccent does not exist")
                    )
                return execute_original(statement, *args, **kwargs)

            with patch("crud.crud_book._eh_postgresql", return_value=True):
                with patch.object(session, "execute", side_effect=execute_falha_no_trgm):
                    itens = sugerir_livros(session, tipo="titulo", termo="dom", limite=5)
            self.assertEqual(len(itens), 1)
            self.assertEqual(itens[0]["titulo"], "Dom Casmurro")

    def test_cache_redis_evita_segunda_consulta_no_banco(self):
        fake_redis = _FakeRedis()
        with self.TestSessionLocal() as session:
            primeira = asyncio.run(
                sugerir_livros_com_cache(
                    db=session,
                    tipo="titulo",
                    termo="Dom Casmurro",
                    limite=5,
                    cache_client=fake_redis,
                )
            )
            self.assertEqual(len(primeira.sugestoes), 1)
            self.assertEqual(len(fake_redis.set_calls), 1)
            self.assertEqual(fake_redis.set_calls[0][1], 300)

            with patch(
                "services.book_service.sugerir_livros",
                side_effect=AssertionError("Não deveria consultar o banco em cache hit"),
            ):
                segunda = asyncio.run(
                    sugerir_livros_com_cache(
                        db=session,
                        tipo="titulo",
                        termo="dom casmurro",
                        limite=5,
                        cache_client=fake_redis,
                    )
                )
            self.assertEqual(len(segunda.sugestoes), 1)
            self.assertEqual(segunda.sugestoes[0].titulo, "Dom Casmurro")


if __name__ == "__main__":
    unittest.main()
