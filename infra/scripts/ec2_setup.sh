#!/usr/bin/env bash
# One-time EC2 bootstrap (Ubuntu 22.04). Run as the default `ubuntu` user:  bash ec2_setup.sh
set -euo pipefail
APP_DIR=/opt/invoice-intelligence

sudo apt-get update -y && sudo apt-get install -y ca-certificates curl gnupg unzip git certbot
# Docker + compose plugin
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update -y && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker "$USER"
# AWS CLI v2 (ECR login uses the instance's IAM role - no static keys on the box)
curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-$(uname -m).zip" -o /tmp/awscliv2.zip && unzip -q -o /tmp/awscliv2.zip -d /tmp && sudo /tmp/aws/install --update
# 2 GB swap (t3.medium is tight when Tesseract + embeddings spike)
if ! swapon --show | grep -q swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
sudo mkdir -p "$APP_DIR"/{infra/nginx,infra/scripts,certbot-www} && sudo chown -R "$USER":"$USER" "$APP_DIR"
echo "Done. Next: copy docker-compose.prod.yml, infra/nginx/nginx.conf, infra/scripts/deploy.sh and a filled .env into $APP_DIR, then log out/in (docker group)."
