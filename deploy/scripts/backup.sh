#!/usr/bin/env bash
# Sauvegarde PostgreSQL compressée et CHIFFRÉE (AES-256, clé dérivée de BACKUP_PASSPHRASE dans .env).
# Garde 14 jours sur le serveur ; copie hors serveur si RCLONE_REMOTE est défini (rclone configuré au préalable).
set -euo pipefail
cd "$(dirname "$0")/.."
getenv() { grep -E "^$1=" .env | head -1 | cut -d= -f2- || true; }
PASS=$(getenv BACKUP_PASSPHRASE)
REMOTE=$(getenv RCLONE_REMOTE)
[ -n "$PASS" ] || { echo "BACKUP_PASSPHRASE absent de .env"; exit 1; }
TAG=${1:-daily}
FILE="backups/sikatenders-$(date -u +%Y%m%d-%H%M%S)-$TAG.sql.gz.enc"
umask 077
SIKA_IMAGE=$(cat .current_image 2>/dev/null || echo unused) \
docker compose -f docker-compose.prod.yml --env-file .env exec -T db pg_dump -U sika -d sikatenders --no-owner \
  | gzip -9 | openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass "pass:$PASS" -out "$FILE"
[ "$(stat -c %s "$FILE")" -gt 100 ] || { echo "Sauvegarde vide !"; rm -f "$FILE"; exit 1; }
sha256sum "$FILE" > "$FILE.sha256"
find backups -name 'sikatenders-*' -mtime +14 -delete
if [ -n "$REMOTE" ] && command -v rclone >/dev/null; then rclone copy "$FILE" "$REMOTE" && rclone copy "$FILE.sha256" "$REMOTE"; fi
echo "Sauvegarde chiffrée OK : $FILE ($(du -h "$FILE" | cut -f1))"
