import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from dotenv import load_dotenv
from services.scraper_client import ScraperClient


def buscar(titulo):
    client = ScraperClient()

    print(f"Iniciando busca: {titulo}")

    try:
        ofertas = client.executar_busca_por_titulo(titulo)

        print(f"\nConcluída: {titulo}")
        print(f"Ofertas encontradas: {len(ofertas)}")

        return titulo, ofertas

    except Exception as erro:
        print(f"\nErro na busca '{titulo}': {erro}")
        return titulo, None


def main():
    load_dotenv()

    titulos = [
        "Alice Através do Espelho",
        "Dom Casmurro",
    ]

    with ThreadPoolExecutor(max_workers=2) as executor:
        resultados = list(executor.map(buscar, titulos))

    print("\n===== RESULTADO FINAL =====")

    for titulo, ofertas in resultados:
        if ofertas is not None:
            print(f"{titulo}: {len(ofertas)} ofertas")
        else:
            print(f"{titulo}: falhou")


if __name__ == "__main__":
    main()
