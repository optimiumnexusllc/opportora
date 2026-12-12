#!/usr/bin/env bash
# Restauration : ./scripts/restore.sh backups/sikatenders-AAAAMMJJ-HHMMSS-daily.sql.gz.enc
set -euo pipefail
cd "$(dirname "$0")/.."
FILE=${1:?usage: restore.sh <fichier.sql.gz.enc>}
PASS=$(grep -E "^BACKUP_PASSPHRASE=" .env | cut -d= -f2-)
[ -f "$FILE.sha256" ] && sha256sum -c "$FILE.sha256"
read -r -p "Remplacer TOUTES les données actuelles par $FILE ? Tapez OUI : " ok
[ "$ok" = "OUI" ] || exit 1
export SIKA_IMAGE=${SIKA_IMAGE:-$(cat .current_image)}
C=(docker compose -f docker-compose.prod.yml --env-file .env)
"${C[@]}" stop web scheduler
"${C[@]}" exec -T db psql -U sika -d postgres -c "DROP DATABASE IF EXISTS sikatenders WITH (FORCE);" -c "CREATE DATABASE sikatenders OWNER sika;"
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -pass "pass:$PASS" -in "$FILE" | gunzip | "${C[@]}" exec -T db psql -U sika -d sikatenders -q
"${C[@]}" start web scheduler
echo "Restauration terminée."
