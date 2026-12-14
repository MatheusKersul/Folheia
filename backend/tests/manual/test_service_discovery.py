import logging
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from services.service_discovery import ServiceDiscovery


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s"
    )

    discovery = ServiceDiscovery()

    servicos = [
        "scraper-amazon",
        "scraper-mercadolivre",
    ]

    for servico in servicos:

        print(f"\nTestando serviço: {servico}")

        instancias = discovery.discover_instances(servico)

        print(f"Instâncias encontradas: {len(instancias)}")

        for instancia in instancias:
            print("\nInstância:")

            print(f"  ID: {instancia.get('InstanceId')}")

            print(
                f"  IP: {instancia.get('Attributes', {}).get('AWS_INSTANCE_IPV4')}"
            )

            print(
                f"  Porta: {instancia.get('Attributes', {}).get('AWS_INSTANCE_PORT')}"
            )

            print(f"  Status: {instancia.get('HealthStatus')}")


if __name__ == "__main__":
    main()
