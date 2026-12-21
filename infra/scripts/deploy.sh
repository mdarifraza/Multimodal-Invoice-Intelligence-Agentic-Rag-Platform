#!/usr/bin/env bash
set -euo pipefail

cd ~/Multimodal-Invoice-Intelligence-Agentic-Rag-Platform

NEW_TAG="${1:?usage: deploy.sh <image_tag>}"
PREV_TAG="$(cat .last_good_tag 2>/dev/null || echo "")"

set -a
source .env
set +a

REGION="${AWS_REGION:-ap-southeast-2}"
COMPOSE="docker compose -f docker-compose.prod.yml"

aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "${ECR_REGISTRY}"

deploy() {
  export IMAGE_TAG="$1"

  $COMPOSE pull backend frontend
  $COMPOSE up -d --remove-orphans
}

healthy() {
  for _ in $(seq 1 30); do
    if curl -fsS http://localhost/api/v1/health >/dev/null 2>&1 || \
       $COMPOSE exec -T backend curl -fsS http://localhost:8000/api/v1/health >/dev/null 2>&1; then
      return 0
    fi

    sleep 5
  done

  return 1
}

echo "Deploying $NEW_TAG (previous good: ${PREV_TAG:-none})"

deploy "$NEW_TAG"

if healthy; then
  echo "$NEW_TAG" > .last_good_tag
  docker image prune -f >/dev/null
  echo "Deploy OK: $NEW_TAG"
else
  echo "Health check FAILED for $NEW_TAG" >&2

  if [ -n "$PREV_TAG" ]; then
    echo "Rolling back to $PREV_TAG" >&2

    deploy "$PREV_TAG"

    if healthy; then
      echo "Rollback OK" >&2
    else
      echo "Rollback FAILED" >&2
    fi
  fi

  exit 1
fi