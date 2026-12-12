#!/usr/bin/env bash
# Sauvegarde PostgreSQL compressée et CHIFFRÉE (AES-256, clé dérivée de BACKUP_PASSPHRASE dans .env).
# Conserve 14 jours sur le serveur ; copie hors serveur si RCLONE_REMOTE est défini (rclone configuré).
#   backup.sh [étiquette]
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export OPP_DIR=${OPP_DIR:-$(cd "$HERE/.." && pwd)}
# shellcheck source=lib.sh
. "$HERE/lib.sh"
cd "$OPP_DIR"
PASS=$(get_kv .env BACKUP_PASSPHRASE)
REMOTE=$(get_kv .env RCLONE_REMOTE)
KEEP_DAYS=$(get_kv .env BACKUP_KEEP_DAYS); KEEP_DAYS=${KEEP_DAYS:-14}
[ -n "$PASS" ] || die "BACKUP_PASSPHRASE absent de .env"
TAG=${1:-daily}
install -d -m 700 backups
FILE="backups/opportora-$(date -u +%Y%m%d-%H%M%S)-$TAG.sql.gz.enc"
umask 077
compose exec -T db pg_dump -U opportora -d opportora --no-owner \
  | gzip -9 | openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt -pass fd:3 -out "$FILE" 3<<<"$PASS"
[ "$(stat -c %s "$FILE")" -gt 100 ] || { rm -f "$FILE"; die "Sauvegarde vide !"; }
sha256sum "$FILE" > "$FILE.sha256"
find backups -name 'opportora-*' -mtime "+$KEEP_DAYS" -delete
if [ -n "$REMOTE" ]; then
  if command -v rclone >/dev/null; then rclone copy "$FILE" "$REMOTE" && rclone copy "$FILE.sha256" "$REMOTE" && ok "Copie hors serveur : $REMOTE"
  else warn "RCLONE_REMOTE est défini mais rclone n'est pas installé (curl https://rclone.org/install.sh | sudo bash)"; fi
fi
ok "Sauvegarde chiffrée : $FILE ($(du -h "$FILE" | cut -f1))"
