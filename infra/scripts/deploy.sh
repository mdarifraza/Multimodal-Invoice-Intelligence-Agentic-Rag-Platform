#!/usr/bin/env bash
# Runs ON the EC2 host (invoked by GitHub Actions over SSH):  ./deploy.sh <image_tag>
# Pull -> up -> smoke test -> automatic rollback to the previous good tag on failure.
set -euo pipefail
cd /opt/invoice-intelligence
NEW_TAG="${1:?usage: deploy.sh <image_tag>}"
PREV_TAG="$(cat .last_good_tag 2>/dev/null || echo "")"
set -a; source .env; set +a
REGION="${AWS_REGION:-ap-south-1}"
COMPOSE="docker compose -f docker-compose.prod.yml"

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ECR_REGISTRY}"

deploy() {
  export IMAGE_TAG="$1"
  $COMPOSE pull backend frontend
  $COMPOSE up -d --remove-orphans          # backend container runs `alembic upgrade head` on start
}
healthy() {
  for _ in $(seq 1 30); do
    if curl -fsS http://localhost/api/v1/health -H "Host: ${DOMAIN:-localhost}" >/dev/null 2>&1 || \
       $COMPOSE exec -T backend curl -fsS http://localhost:8000/api/v1/health >/dev/null 2>&1; then return 0; fi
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
    deploy "$PREV_TAG" && healthy && echo "Rollback OK" >&2
  fi
  exit 1
fi
