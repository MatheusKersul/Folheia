"""
Lista e remove instâncias obsoletas/inalcançáveis registradas no AWS Cloud Map.

Por padrão roda em modo somente leitura (--dry-run). Para efetivar a remoção,
passe explicitamente --apply.

Exemplos (a partir da raiz do repositório):
    python scripts/cleanup_cloudmap.py
    python scripts/cleanup_cloudmap.py --remove-ip 192.168.0.7 --apply
    python scripts/cleanup_cloudmap.py --purge-unreachable --apply
    python scripts/cleanup_cloudmap.py --keep-ip 172.31.10.11 --keep-ip 172.31.10.12 --apply
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv

load_dotenv(BACKEND_DIR / ".env")

import boto3


def porta_acessivel(ip: str, porta: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((ip, porta), timeout=timeout):
            return True
    except OSError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audita e limpa instâncias antigas dos scrapers no AWS Cloud Map."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Efetiva a remoção no Cloud Map (sem esta flag, apenas simula).",
    )
    parser.add_argument(
        "--purge-unreachable",
        action="store_true",
        help="Marca para remoção instâncias cujo IP:porta não responde via TCP.",
    )
    parser.add_argument(
        "--remove-ip",
        action="append",
        default=[],
        help="Marca para remoção qualquer instância com este IP (pode repetir).",
    )
    parser.add_argument(
        "--keep-ip",
        action="append",
        default=[],
        help="Mantém apenas instâncias cujo IP esteja nesta lista (pode repetir).",
    )
    args = parser.parse_args()

    region = os.getenv("AWS_REGION", "us-east-2")
    servicos = [
        ("scraper-amazon", os.getenv("CLOUD_MAP_SERVICE_ID")),
        ("scraper-mercadolivre", os.getenv("CLOUD_MAP_MERCADO_LIVRE_SERVICE_ID")),
    ]

    client = boto3.client("servicediscovery", region_name=region)
    remove_ips = set(args.remove_ip)
    keep_ips = set(args.keep_ip)
    total_marcadas = 0

    for nome, service_id in servicos:
        if not service_id:
            print(f"[AVISO] Service ID ausente para '{nome}', pulando.")
            continue

        print(f"\n=== Serviço: {nome} ({service_id}) ===")
        paginator = client.get_paginator("list_instances")
        instancias = []
        for pagina in paginator.paginate(ServiceId=service_id):
            instancias.extend(pagina.get("Instances", []))

        if not instancias:
            print("  (nenhuma instância registrada)")
            continue

        for inst in instancias:
            inst_id = inst["Id"]
            attrs = inst.get("Attributes", {})
            ip = attrs.get("AWS_INSTANCE_IPV4", "")
            porta_str = attrs.get("AWS_INSTANCE_PORT", "0")
            porta = int(porta_str) if porta_str.isdigit() else 0

            motivo = None
            if remove_ips and ip in remove_ips:
                motivo = f"IP {ip} em --remove-ip"
            elif keep_ips and ip not in keep_ips:
                motivo = f"IP {ip} fora de --keep-ip"
            elif args.purge_unreachable and (not ip or not porta or not porta_acessivel(ip, porta)):
                motivo = f"{ip}:{porta} inacessível via TCP"

            status = f"REMOVER ({motivo})" if motivo else "MANTER"
            print(f"  - {inst_id:<36} {ip}:{porta:<6} -> {status}")

            if motivo:
                total_marcadas += 1
                if args.apply:
                    resp = client.deregister_instance(
                        ServiceId=service_id,
                        InstanceId=inst_id,
                    )
                    print(f"    -> Removida! OperationId={resp['OperationId']}")

    print(
        f"\nResumo: {total_marcadas} instância(s) marcada(s) para remoção. "
        + ("Alterações aplicadas." if args.apply else "Modo dry-run (passe --apply para remover).")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
