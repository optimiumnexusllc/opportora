#!/usr/bin/env bash
# Déploiement d'une version (appelé par GitHub Actions, ou à la main) :
#   ./scripts/deploy.sh ghcr.io/<compte>/<depot>:<sha>
# Étapes : sauvegarde → migrations → redémarrage → contrôle de santé → retour arrière automatique si échec.
set -euo pipefail
cd "$(dirname "$0")/.."
NEW_IMAGE=${1:?usage: deploy.sh <image:tag>}
PREV_IMAGE=$(cat .current_image 2>/dev/null || true)
COMPOSE=(docker compose -f docker-compose.prod.yml --env-file .env)
log() { printf '\033[1;34m[deploy %s]\033[0m %s\n' "$(date -u +%H:%M:%S)" "$*"; }

log "Image : $NEW_IMAGE (précédente : ${PREV_IMAGE:-aucune})"
export SIKA_IMAGE=$NEW_IMAGE
if [[ "$NEW_IMAGE" == */* ]]; then "${COMPOSE[@]}" pull web scheduler; fi  # image locale : pas de pull
"${COMPOSE[@]}" up -d db redis
if [ -n "$PREV_IMAGE" ]; then log "Sauvegarde avant migration"; ./scripts/backup.sh pre-deploy; fi

log "Migrations de la base"
"${COMPOSE[@]}" run --rm --no-deps web alembic upgrade head

log "Démarrage"
"${COMPOSE[@]}" up -d --remove-orphans web scheduler caddy

healthy=0
for _ in $(seq 1 30); do
  if "${COMPOSE[@]}" exec -T web python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3).status==200 else 1)" 2>/dev/null; then
    healthy=1; break; fi
  sleep 3
done

if [ "$healthy" = 1 ]; then
  echo "$NEW_IMAGE" > .current_image
  echo "$(date -u +%FT%TZ) $NEW_IMAGE" >> .deploy_history
  docker image prune -f >/dev/null
  log "✔ Version en ligne"
  exit 0
fi

log "✖ Contrôle de santé en échec"
"${COMPOSE[@]}" logs --tail 80 web || true
if [ -n "$PREV_IMAGE" ]; then
  log "Retour à $PREV_IMAGE (les migrations déjà appliquées restent : elles doivent être rétrocompatibles)"
  export SIKA_IMAGE=$PREV_IMAGE
  "${COMPOSE[@]}" up -d web scheduler
fi
exit 1
