#!/usr/bin/env bash
# Restauration d'une sauvegarde chiffrée (la base actuelle est d'abord sauvegardée) :
#   restore.sh <fichier.sql.gz.enc> [--yes]
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export OPP_DIR=${OPP_DIR:-$(cd "$HERE/.." && pwd)}
# shellcheck source=lib.sh
. "$HERE/lib.sh"
cd "$OPP_DIR"
FILE="" YES=0
for a in "$@"; do case "$a" in --yes|-y) YES=1 ;; *) FILE=$a ;; esac; done
[ -n "$FILE" ] || FILE=$(find backups -maxdepth 1 -name 'opportora-*.sql.gz.enc' -printf '%T@ %p\n' 2>/dev/null | sort -rn | head -1 | cut -d' ' -f2-)
[ -f "$FILE" ] || die "Sauvegarde introuvable : ${FILE:-aucune dans backups/}"
PASS=$(get_kv .env BACKUP_PASSPHRASE)
[ -f "$FILE.sha256" ] && { sha256sum -c --quiet "$FILE.sha256" || die "Empreinte invalide : fichier altéré"; }
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass fd:3 -in "$FILE" 3<<<"$PASS" | gunzip -t \
  || die "Impossible de déchiffrer $FILE (phrase BACKUP_PASSPHRASE différente ?)"
if [ "$YES" != 1 ]; then
  read -r -p "Remplacer TOUTES les données actuelles par $FILE ? Tapez OUI : " answer
  [ "$answer" = "OUI" ] || die "Restauration annulée."
fi
"$HERE/backup.sh" before-restore
compose stop web scheduler
compose exec -T db psql -q -U opportora -d postgres -c "DROP DATABASE IF EXISTS opportora WITH (FORCE);" -c "CREATE DATABASE opportora OWNER opportora;"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass fd:3 -in "$FILE" 3<<<"$PASS" | gunzip \
  | compose exec -T db psql -q -v ON_ERROR_STOP=1 -U opportora -d opportora >/dev/null
compose run --rm --no-deps web alembic upgrade head
compose start web scheduler
ok "Restauration terminée : $FILE"
