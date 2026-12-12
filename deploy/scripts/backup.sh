#!/usr/bin/env bash
# Sauvegarde compressée de PostgreSQL. Garde 14 jours. Copie hors serveur si RCLONE_REMOTE est défini dans .env
# (ex. RCLONE_REMOTE=b2:sikatenders-backups ; configurez rclone au préalable avec `rclone config`).
set -euo pipefail
cd "$(dirname "$0")/.."
RCLONE_REMOTE=$(grep -E "^RCLONE_REMOTE=" .env | cut -d= -f2- || true)
TAG=${1:-daily}
FILE="backups/sikatenders-$(date -u +%Y%m%d-%H%M%S)-$TAG.sql.gz"
docker compose -f docker-compose.prod.yml exec -T db pg_dump -U sika -d sikatenders --no-owner | gzip -9 > "$FILE"
[ -s "$FILE" ] || { echo "Sauvegarde vide !"; rm -f "$FILE"; exit 1; }
find backups -name 'sikatenders-*.sql.gz' -mtime +14 -delete
if [ -n "${RCLONE_REMOTE:-}" ] && command -v rclone >/dev/null; then rclone copy "$FILE" "$RCLONE_REMOTE"; fi
echo "Sauvegarde OK : $FILE ($(du -h "$FILE" | cut -f1))"
