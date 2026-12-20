#!/usr/bin/env bash
# Nightly backup (cron):  0 2 * * * /opt/invoice-intelligence/infra/scripts/backup.sh
set -euo pipefail
cd /opt/invoice-intelligence; set -a; source .env; set +a
STAMP=$(date +%F); BUCKET="${BACKUP_BUCKET:?set BACKUP_BUCKET in .env}"
docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip | aws s3 cp - "s3://$BUCKET/postgres/$STAMP.sql.gz"
docker run --rm -v invoice-intelligence_uploads:/data alpine tar czf - -C /data . | aws s3 cp - "s3://$BUCKET/uploads/$STAMP.tgz"
# Qdrant is derived data: it is rebuilt from Postgres at startup, so it is intentionally not backed up.
