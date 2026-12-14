#!/usr/bin/env bash
# Prepara uma EC2 limpa (Ubuntu 22.04/24.04 ou Amazon Linux 2023) para rodar o Folheia:
# 1. Configura 1 GB de swap (evita falta de memória durante docker build em t3.micro)
# 2. Instala Docker, Docker Compose v2 e Git
# 3. Detecta o IP privado na VPC e o Instance ID via AWS IMDSv2 e grava deploy/.env
#
# Uso na EC2 (a partir da pasta do projeto):
#   bash deploy/ec2-bootstrap.sh back-1
#   bash deploy/ec2-bootstrap.sh back-2
#   bash deploy/ec2-bootstrap.sh data-1
#   bash deploy/ec2-bootstrap.sh front-1

set -euo pipefail

NODE_LABEL="${1:-}"

echo "==> [1/4] Configurando swap de 1 GB (se ainda não existir)..."
if ! swapon --show | grep -q "/swapfile"; then
  sudo fallocate -l 1G /swapfile 2>/dev/null || sudo dd if=/dev/zero of=/swapfile bs=1M count=1024
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  if ! grep -q "/swapfile" /etc/fstab; then
    echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab >/dev/null
  fi
  echo "Swap de 1 GB ativado."
else
  echo "Swap já ativo."
fi

echo "==> [2/4] Instalando Docker e Docker Compose..."
if ! command -v docker >/dev/null 2>&1; then
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -y
    sudo apt-get install -y ca-certificates curl git
    curl -fsSL https://get.docker.com | sudo sh
    sudo apt-get install -y docker-compose-plugin
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf update -y
    sudo dnf install -y docker git
    sudo mkdir -p /usr/local/lib/docker/cli-plugins
    ARCH="$(uname -m)"
    sudo curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${ARCH}" \
      -o /usr/local/lib/docker/cli-plugins/docker-compose
    sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
  else
    echo "ERRO: gerenciador de pacotes não suportado. Instale Docker manualmente." >&2
    exit 1
  fi
  sudo systemctl enable --now docker
  sudo usermod -aG docker "$USER" || true
else
  echo "Docker já instalado: $(docker --version)"
fi

echo "==> [3/4] Detectando IP privado e Instance ID via AWS IMDSv2..."
IMDS_TOKEN="$(curl -sS -m 2 -X PUT "http://169.254.169.254/latest/api/token" \
  -H "X-aws-ec2-metadata-token-ttl-seconds: 60" || true)"

if [ -n "$IMDS_TOKEN" ]; then
  HOST_PRIVATE_IP="$(curl -sS -m 2 -H "X-aws-ec2-metadata-token: $IMDS_TOKEN" \
    "http://169.254.169.254/latest/meta-data/local-ipv4")"
  EC2_INSTANCE_ID="$(curl -sS -m 2 -H "X-aws-ec2-metadata-token: $IMDS_TOKEN" \
    "http://169.254.169.254/latest/meta-data/instance-id")"
else
  HOST_PRIVATE_IP="$(hostname -I | awk '{print $1}')"
  EC2_INSTANCE_ID="$(hostname)"
fi

NODE_ID="${NODE_LABEL:-$EC2_INSTANCE_ID}"

echo "==> [4/4] Gravando deploy/.env..."
mkdir -p deploy
cat <<EOF > deploy/.env
NODE_ID=${NODE_ID}
HOST_PRIVATE_IP=${HOST_PRIVATE_IP}
EC2_INSTANCE_ID=${EC2_INSTANCE_ID}
APP_ENV=production
DB_SSLMODE=require
DB_POOL_SIZE=5
DB_MAX_OVERFLOW=5
SCRAPER_CONNECT_TIMEOUT=3
VITE_API_URL=/api
FRONTEND_PORT=80
EOF

echo ""
echo "====================================================="
echo "Bootstrap concluído!"
echo "  NODE_ID:         ${NODE_ID}"
echo "  HOST_PRIVATE_IP: ${HOST_PRIVATE_IP}"
echo "  EC2_INSTANCE_ID: ${EC2_INSTANCE_ID}"
echo ""
echo "IMPORTANTE: se o Docker acabou de ser instalado, rode:"
echo "  newgrp docker"
echo "antes de executar 'docker compose ... up -d --build'."
echo "====================================================="
