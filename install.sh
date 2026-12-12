#!/usr/bin/env bash
# =============================================================================
#  SikaTenders — installation TOUT-EN-UN sur un VPS neuf (Ubuntu 22.04/24.04, Debian 12)
#
#  curl -fsSL https://raw.githubusercontent.com/<compte>/<depot>/main/install.sh -o install.sh
#  sudo bash install.sh --domain sikatenders.com --email vous@exemple.com --repo <compte>/<depot> \
#       [--token <jeton GitHub en lecture, si dépôt privé>] [--admin vous@exemple.com] \
#       [--admin-ips "203.0.113.4/32"] [--image ghcr.io/<compte>/<depot>:latest] [--with-deerflow]
#
#  Ce que fait le script, dans l'ordre :
#   1. prépare et sécurise le serveur (pare-feu, SSH, fail2ban, noyau, Docker, swap, sauvegardes) ;
#   2. récupère le code, construit l'image (ou télécharge celle de GitHub) ;
#   3. démarre la pile (PostgreSQL, Redis, application, planificateur, Caddy HTTPS) et applique les migrations ;
#   4. crée le compte administrateur ; 5. installe DeerFlow si demandé.
#  Idempotent : relancez-le sans risque pour réparer ou mettre à jour.
# =============================================================================
set -euo pipefail
DOMAIN="" EMAIL="" REPO="" TOKEN="" ADMIN="" IMAGE="" ADMIN_IPS="0.0.0.0/0 ::/0" DEERFLOW=0
APP_DIR=/opt/sikatenders
while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN=$2; shift 2 ;;  --email) EMAIL=$2; shift 2 ;;  --repo) REPO=$2; shift 2 ;;
    --token) TOKEN=$2; shift 2 ;;    --admin) ADMIN=$2; shift 2 ;;  --image) IMAGE=$2; shift 2 ;;
    --admin-ips) ADMIN_IPS=$2; shift 2 ;;  --with-deerflow) DEERFLOW=1; shift ;;
    *) echo "Option inconnue : $1"; exit 1 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "À lancer avec sudo."; exit 1; }
[ -n "$DOMAIN" ] && [ -n "$EMAIL" ] && [ -n "$REPO" ] || { sed -n '4,9p' "$0"; exit 1; }
ADMIN=${ADMIN:-$EMAIL}
step() { printf '\n\033[1;32m━━ %s\033[0m\n' "$*"; }

step "1/5 Code source"
apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq git ca-certificates curl
mkdir -p "$APP_DIR"
URL="https://github.com/$REPO.git"
[ -n "$TOKEN" ] && AUTH_URL="https://x-access-token:$TOKEN@github.com/$REPO.git" || AUTH_URL=$URL
if [ -d "$APP_DIR/src/.git" ]; then
  git -C "$APP_DIR/src" pull --ff-only "$AUTH_URL" main
else
  git clone --depth 50 "$AUTH_URL" "$APP_DIR/src"
  git -C "$APP_DIR/src" remote set-url origin "$URL"   # le jeton n'est jamais conservé sur le disque
fi

step "2/5 Préparation et sécurisation du serveur"
bash "$APP_DIR/src/deploy/scripts/bootstrap_vps.sh" --domain "$DOMAIN" --email "$EMAIL" --repo "$REPO" \
     --src "$APP_DIR/src" --admin-ips "$ADMIN_IPS"
chown -R deploy:deploy "$APP_DIR"

step "3/5 Image de l'application"
if [ -n "$IMAGE" ]; then
  [ -n "$TOKEN" ] && echo "$TOKEN" | docker login ghcr.io -u x-access-token --password-stdin
  docker pull "$IMAGE"
  [ -n "$TOKEN" ] && docker logout ghcr.io
else
  IMAGE="sikatenders:$(git -C "$APP_DIR/src" rev-parse --short=12 HEAD)"
  docker build --pull -t "$IMAGE" --build-arg GIT_SHA="$(git -C "$APP_DIR/src" rev-parse HEAD)" "$APP_DIR/src"
fi

step "4/5 Démarrage, migrations et contrôle de santé"
sudo -u deploy bash -c "cd $APP_DIR && ./scripts/deploy.sh '$IMAGE'"
sudo -u deploy sikactl create-admin "$ADMIN" --country CI || true

step "5/5 Options"
if [ "$DEERFLOW" = 1 ]; then sudo -u deploy bash "$APP_DIR/scripts/install_deerflow.sh"; fi

IP=$(curl -fsS https://api.ipify.org || hostname -I | awk '{print $1}')
RESOLVED=$(dig +short "$DOMAIN" A | tail -1)
cat <<MSG

✔ SikaTenders est installé.
  • Site        : https://$DOMAIN   (certificat HTTPS automatique dès que le DNS pointe vers $IP)
  • DNS actuel  : $DOMAIN → ${RESOLVED:-non résolu}  $( [ "$RESOLVED" = "$IP" ] && echo "✔" || echo "⚠ créez les enregistrements A de $DOMAIN et www.$DOMAIN vers $IP")
  • Console     : https://$DOMAIN/admin  (activez d'abord la double authentification, menu Sécurité)
  • Pilotage    : sikactl status | logs | backup | update | rollback | sources | veille
  • Clés        : complétez $APP_DIR/.env (LLM, SMTP, paiements, WhatsApp) puis « sikactl restart »
  • GitHub      : ajoutez VPS_HOST, VPS_USER, VPS_SSH_KEY (clé affichée plus haut) pour le déploiement continu
MSG
