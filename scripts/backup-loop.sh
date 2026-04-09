#!/bin/sh
set -eu
INTERVAL_SEC="${BACKUP_INTERVAL_SEC:-21600}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"
mkdir -p /backups

while true; ts=$(date -u +%Y%m%d_%H%M%S); do
  FILE="/backups/pg_dump_${ts}.sql.gz"
  echo "Starting backup ${FILE}"
  pg_dump | gzip > "${FILE}" || echo "pg_dump failed"
  find /backups -name "pg_dump_*.sql.gz" -mtime "+${RETENTION_DAYS}" -delete 2>/dev/null || true
  echo "Sleeping ${INTERVAL_SEC}s"
  sleep "${INTERVAL_SEC}"
done
