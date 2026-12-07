
from concurrent.futures import ThreadPoolExecutor
from dotenv import load_dotenv

from services.scraper_client import ScraperClient

load_dotenv()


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