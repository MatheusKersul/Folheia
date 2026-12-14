import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from dotenv import load_dotenv
from services.scraper_client import ScraperClient


def main():
    load_dotenv()

    client = ScraperClient()

    ofertas = client.executar_busca_por_titulo(
        "Alice Através do Espelho"
    )

    print(f"Ofertas encontradas: {len(ofertas)}")

    for oferta in ofertas:
        print(oferta)


if __name__ == "__main__":
    main()
