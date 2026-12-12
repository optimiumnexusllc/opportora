#!/usr/bin/env bash
# Restauration d'une sauvegarde : ./scripts/restore.sh backups/sikatenders-AAAAMMJJ-HHMMSS-daily.sql.gz
set -euo pipefail
cd "$(dirname "$0")/.."
FILE=${1:?usage: restore.sh <fichier.sql.gz>}
read -r -p "Remplacer TOUTES les données actuelles par $FILE ? Tapez OUI : " ok
[ "$ok" = "OUI" ] || exit 1
C=(docker compose -f docker-compose.prod.yml --env-file .env)
"${C[@]}" stop web scheduler
"${C[@]}" exec -T db psql -U sika -d postgres -c "DROP DATABASE IF EXISTS sikatenders WITH (FORCE);" -c "CREATE DATABASE sikatenders OWNER sika;"
gunzip -c "$FILE" | "${C[@]}" exec -T db psql -U sika -d sikatenders -q
"${C[@]}" start web scheduler
echo "Restauration terminée."
