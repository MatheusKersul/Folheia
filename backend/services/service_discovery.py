import logging
import os
import socket

import boto3
import requests
from botocore.exceptions import BotoCoreError, ClientError


logger = logging.getLogger(__name__)

IMDS_BASE_URL = "http://169.254.169.254/latest"


class ServiceDiscovery:
    def __init__(self):
        self.region = os.getenv(
            "AWS_REGION",
            "us-east-2"
        )

        self.namespace_name = os.getenv(
            "CLOUD_MAP_NAMESPACE",
            "Folheia"
        )

        self.client = boto3.client(
            "servicediscovery",
            region_name=self.region
        )

    def _get_local_ip(self):
        connection = socket.socket(
            socket.AF_INET,
            socket.SOCK_DGRAM
        )

        try:
            connection.connect(("8.8.8.8", 80))
            return connection.getsockname()[0]
        finally:
            connection.close()

    def _get_ec2_metadata(self, path: str) -> str | None:
        """Consulta metadados da EC2 via IMDSv2 com timeout curto."""
        try:
            token_resp = requests.put(
                f"{IMDS_BASE_URL}/api/token",
                headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"},
                timeout=0.5,
            )
            token_resp.raise_for_status()
            token = token_resp.text.strip()
            meta_resp = requests.get(
                f"{IMDS_BASE_URL}/meta-data/{path.lstrip('/')}",
                headers={"X-aws-ec2-metadata-token": token},
                timeout=0.5,
            )
            meta_resp.raise_for_status()
            valor = meta_resp.text.strip()
            return valor or None
        except requests.RequestException:
            return None

    def _usar_imds(self) -> bool:
        flag = os.getenv("AWS_USE_EC2_METADATA", "").strip().lower()
        if flag in ("true", "1", "yes"):
            return True
        if flag in ("false", "0", "no"):
            return False
        app_env = os.getenv("APP_ENV", "development").strip().lower()
        return app_env in ("production", "prod")

    def _resolve_advertise_ip(self) -> str:
        ip_configurado = os.getenv("SERVICE_ADVERTISE_IP", "").strip()
        if ip_configurado:
            return ip_configurado
        if self._usar_imds():
            ip_ec2 = self._get_ec2_metadata("local-ipv4")
            if ip_ec2:
                return ip_ec2
        return self._get_local_ip()

    def _resolve_instance_id(self, instance_id: str | None) -> str:
        if instance_id:
            return instance_id
        id_configurado = os.getenv("SERVICE_INSTANCE_ID", "").strip()
        if id_configurado:
            return id_configurado
        if self._usar_imds():
            ec2_id = self._get_ec2_metadata("instance-id")
            if ec2_id:
                return f"service-{ec2_id}"
        return f"service-{socket.gethostname()}"

    def register_instance(
        self,
        service_id: str,
        port: int,
        instance_id: str | None = None
    ):
        """
        Registra uma instância de um serviço no AWS Cloud Map.
        """

        ip = self._resolve_advertise_ip()
        instance_id = self._resolve_instance_id(instance_id)

        logger.info("Registrando serviço no Cloud Map...")
        logger.info("Service ID: %s", service_id)
        logger.info("Instance ID: %s", instance_id)
        logger.info("IP: %s", ip)
        logger.info("Porta: %s", port)

        try:
            response = self.client.register_instance(
                ServiceId=service_id,
                InstanceId=instance_id,
                Attributes={
                    "AWS_INSTANCE_IPV4": ip,
                    "AWS_INSTANCE_PORT": str(port),
                }
            )

            logger.info(
                "Serviço registrado com sucesso. OperationId: %s",
                response["OperationId"]
            )

            return instance_id

        except (BotoCoreError, ClientError) as error:
            logger.error(
                "Erro ao registrar serviço no Cloud Map: %s",
                error
            )
            raise

    def discover_instances(self, service_name: str):
        """
        Descobre as instâncias de um serviço pelo nome
        dentro do namespace configurado.
        """

        logger.info(
            "Procurando instâncias do serviço '%s'...",
            service_name
        )

        try:
            response = self.client.discover_instances(
                NamespaceName=self.namespace_name,
                ServiceName=service_name,
                HealthStatus="HEALTHY_OR_ELSE_ALL"
            )

            instances = response.get("Instances", [])

            logger.info(
                "Encontradas %d instância(s) do serviço '%s'.",
                len(instances),
                service_name
            )

            return instances

        except (BotoCoreError, ClientError) as error:
            logger.error(
                "Erro ao descobrir serviço '%s': %s",
                service_name,
                error
            )
            return []

    def deregister_instance(
        self,
        service_id: str,
        instance_id: str
    ):
        """
        Remove uma instância de um serviço do Cloud Map.
        """

        logger.info(
            "Removendo instância '%s' do serviço '%s'...",
            instance_id,
            service_id
        )

        try:
            response = self.client.deregister_instance(
                ServiceId=service_id,
                InstanceId=instance_id
            )

            logger.info(
                "Instância removida do Cloud Map. OperationId: %s",
                response["OperationId"]
            )

        except (BotoCoreError, ClientError) as error:
            logger.error(
                "Erro ao remover instância do Cloud Map: %s",
                error
            )
            raise