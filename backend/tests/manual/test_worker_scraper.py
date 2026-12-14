import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from dotenv import load_dotenv

from services.queue_service import QueueService
from worker import processar_tarefa


class QueueServiceTeste(QueueService):
    def __init__(self):
        self.queue_key = "queue:scrape"
        self.catalog_queue_key = "queue:catalog:ingest"

    def lock_isbn(self, isbn, ttl=120):
        class LockTeste:
            def __enter__(self):
                print(f"Lock adquirido para ISBN {isbn}")
                return True

            def __exit__(self, exc_type, exc_value, traceback):
                print(f"Lock liberado para ISBN {isbn}")

        return LockTeste()

    def rem_chave_temp(self, isbn):
        print(f"Chave temporária removida: {isbn}")

    def salvar_resultado(self, isbn, dados, ttl=86400):
        print(
            f"Resultado salvo para ISBN {isbn}: "
            f"{len(dados)} ofertas"
        )

    def registrar_metrica_tarefa(
        self,
        worker_id,
        isbn,
        duracao_segundos,
        sucesso=True,
        num_ofertas=0
    ):
        print(
            f"Métrica registrada: ISBN {isbn}, "
            f"sucesso={sucesso}, ofertas={num_ofertas}, "
            f"duração={duracao_segundos}s"
        )

    def enfileirar_ingestao_catalogo(self, isbn, dados):
        print(
            f"ISBN {isbn} enfileirado para ingestão "
            f"com {len(dados)} ofertas"
        )


class ScraperClientTeste:
    def executar_scraping(self, isbn):
        print(f"Simulando scraping do ISBN {isbn}")

        return [
            {
                "loja": "Amazon",
                "preco": 39.90,
                "link": "https://amazon.com.br/livro"
            }
        ]


def main():
    load_dotenv()

    scraper_client = ScraperClientTeste()
    queue_service = QueueServiceTeste()

    tarefa = {
        "isbn": "9788594540188"
    }

    processar_tarefa(
        queue_service,
        scraper_client,
        tarefa
    )


if __name__ == "__main__":
    main()
