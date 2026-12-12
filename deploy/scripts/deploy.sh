#!/usr/bin/env bash
# =============================================================================
#  Opportora — mise en ligne d'une version (appelé par install.sh, « opportora update » et GitHub Actions)
#    deploy.sh <image:tag> [commit]
#  Sauvegarde → migrations → démarrage → contrôle de santé → retour arrière automatique en cas d'échec.
# =============================================================================
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export OPP_DIR=${OPP_DIR:-$(cd "$HERE/.." && pwd)}
# shellcheck source=lib.sh
. "$HERE/lib.sh"
cd "$OPP_DIR"

NEW_IMAGE=${1:?usage : deploy.sh <image:tag> [commit]}
SHA=${2:-}
PREV_IMAGE=$(cat .current_image 2>/dev/null || true)
LOCK=$OPP_DIR/.deploy.lock
exec 9>"$LOCK"
flock -n 9 || die "Un déploiement est déjà en cours."
log() { printf '\033[1;34m[déploiement %s]\033[0m %s\n' "$(date -u +%H:%M:%S)" "$*"; }

log "Nouvelle version : $NEW_IMAGE (en ligne : ${PREV_IMAGE:-aucune})"
export OPP_IMAGE=$NEW_IMAGE
if [[ "$NEW_IMAGE" == */* ]] && ! docker image inspect "$NEW_IMAGE" >/dev/null 2>&1; then
  compose pull -q web scheduler
fi
compose up -d --wait db redis

if [ -n "$PREV_IMAGE" ]; then
  log "Sauvegarde avant migration"
  "$HERE/backup.sh" pre-deploy
fi

log "Migrations de la base"
compose run --rm --no-deps web alembic upgrade head

log "Démarrage des services"
compose up -d --remove-orphans web scheduler caddy

healthy=0
for _ in $(seq 1 40); do
  if compose exec -T web python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3).status==200 else 1)" >/dev/null 2>&1; then
    healthy=1; break
  fi
  sleep 3
done

if [ "$healthy" = 1 ]; then
  # Caddyfile remplacé de façon atomique : le conteneur voit encore l'ancien fichier, on le recrée.
  if ! compose exec -T caddy cat /etc/caddy/Caddyfile 2>/dev/null | cmp -s - Caddyfile; then
    log "Nouvelle configuration du proxy HTTPS"
    compose up -d --force-recreate --no-deps caddy
  fi
  echo "$NEW_IMAGE" > .current_image
  printf '%s %s %s\n' "$(date -u +%FT%TZ)" "$NEW_IMAGE" "${SHA:--}" >> .deploy_history
  # On garde les 3 dernières images de l'application pour pouvoir revenir en arrière hors ligne
  docker image ls --format '{{.Repository}}:{{.Tag}} {{.CreatedAt}}' \
    | grep -E '^(opportora|ghcr\.io/[^ ]*/opportora):' | sort -k2 -r | awk 'NR>3 {print $1}' \
    | grep -vxF "$NEW_IMAGE" | xargs -r docker image rm >/dev/null 2>&1 || true
  docker image prune -f >/dev/null 2>&1 || true
  log "✔ Version en ligne"
  exit 0
fi

log "✖ Contrôle de santé en échec"
compose logs --tail 80 web || true
if [ -n "$PREV_IMAGE" ] && [ "$PREV_IMAGE" != "$NEW_IMAGE" ]; then
  log "Retour à $PREV_IMAGE (les migrations appliquées restent : elles sont écrites pour être rétrocompatibles)"
  export OPP_IMAGE=$PREV_IMAGE
  compose up -d web scheduler
fi
exit 1
