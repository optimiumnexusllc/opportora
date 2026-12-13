#!/usr/bin/env bash
# =============================================================================
#  Opportora — installation, mise à jour et mise en service TOUT-EN-UN
#  Serveur neuf Ubuntu 22.04 / 24.04 ou Debian 12, en root.
#
#  Une seule commande (le script clone lui-même le dépôt) :
#    curl -fsSL https://raw.githubusercontent.com/optimiumnexusllc/opportora/main/install.sh \
#      | sudo bash -s -- --domain opportora.com --email vous@exemple.com
#
#  Ou, étape par étape, avec le git clone explicite :
#    sudo apt-get update && sudo apt-get install -y git
#    sudo git clone https://github.com/optimiumnexusllc/opportora.git /opt/opportora/src
#    sudo bash /opt/opportora/src/install.sh --domain opportora.com --email vous@exemple.com
#
#  Options :
#    --domain D          domaine principal (obligatoire ; « localhost » pour un essai local)
#    --email E           e-mail de l'exploitant : certificats HTTPS, alertes (obligatoire)
#    --admin E           compte administrateur de la plateforme (par défaut : --email)
#    --admin-country CC  pays du compte administrateur (par défaut : CI)
#    --repo C/D          dépôt GitHub (par défaut : optimiumnexusllc/opportora)
#    --ref R             branche, étiquette ou commit à installer (par défaut : main)
#    --token T           jeton de lecture GitHub, seulement si le dépôt est privé (jamais conservé)
#    --image-source S    auto (image testée par la CI si disponible, sinon construction) | ghcr | build
#    --env-file F        fichier de clés à reprendre (SMTP, IA, paiements…) : fusionné dans .env
#    --admin-ips "…"     adresses autorisées à ouvrir /admin (ex. "203.0.113.4/32")
#    --auto-update       mises à jour automatiques chaque nuit (seulement des versions validées par la CI)
#    --with-deerflow     installe aussi DeerFlow (analyse approfondie des dossiers)
#    --skip-hardening    ne touche ni au pare-feu, ni à SSH, ni au noyau (conteneurs, essais, CI)
#    --dir DOSSIER       dossier d'installation (par défaut : /opt/opportora)
#    --yes               aucune question (installation sans surveillance)
#    --check             vérifications préalables seulement
#
#  Idempotent : relancez la même commande pour réparer ou reprendre une installation interrompue.
#  Ensuite, tout se pilote avec la commande « opportora » (mise à jour : opportora update).
# =============================================================================
set -Eeuo pipefail

# --------------------------------------------------------------------------- arguments ---
ARGS=("$@")
DOMAIN="" EMAIL="" ADMIN="" ADMIN_COUNTRY=CI REPO="" REF="" TOKEN="" IMAGE_SOURCE="" ENV_FILE="" ADMIN_IPS=""
AUTO_UPDATE=0 DEERFLOW=0 HARDEN=1 YES=0 CHECK_ONLY=0 DIR=/opt/opportora
while [ $# -gt 0 ]; do
  case "$1" in
    --domain) DOMAIN=$2; shift 2 ;;            --email) EMAIL=$2; shift 2 ;;
    --admin) ADMIN=$2; shift 2 ;;              --admin-country) ADMIN_COUNTRY=$2; shift 2 ;;
    --repo) REPO=$2; shift 2 ;;                --ref) REF=$2; shift 2 ;;
    --token) TOKEN=$2; shift 2 ;;              --image-source) IMAGE_SOURCE=$2; shift 2 ;;
    --env-file) ENV_FILE=$2; shift 2 ;;        --admin-ips) ADMIN_IPS=$2; shift 2 ;;
    --auto-update) AUTO_UPDATE=1; shift ;;     --with-deerflow) DEERFLOW=1; shift ;;
    --skip-hardening) HARDEN=0; shift ;;       --dir) DIR=$2; shift 2 ;;
    --yes|-y) YES=1; shift ;;                  --check) CHECK_ONLY=1; shift ;;
    -h|--help) sed -n '2,40p' "${BASH_SOURCE[0]:-$0}" 2>/dev/null | sed 's/^#  \{0,1\}//'; exit 0 ;;
    *) echo "Option inconnue : $1 (voir --help)"; exit 1 ;;
  esac
done
[ "$(id -u)" = 0 ] || { echo "À lancer en root : sudo bash install.sh …"; exit 1; }
REPO=${REPO:-optimiumnexusllc/opportora}
case "$REPO" in */*) ;; *) echo "--repo attend la forme compte/dépôt"; exit 1 ;; esac
export OPP_GIT_TOKEN=$TOKEN

# ------------------------------------------------- amorçage : récupérer les sources (git clone) ---
# L'installateur s'exécute toujours depuis $DIR/src, à la version demandée : lancé par « curl … | bash »
# ou depuis un autre dossier, il clone (ou met à jour) le dépôt, puis relance la version clonée.
SELF=${BASH_SOURCE[0]:-}
SELF_DIR=$( { [ -n "$SELF" ] && [ -f "$SELF" ] && cd "$(dirname "$SELF")" && pwd; } || true)
if [ -z "${OPP_REEXEC:-}" ]; then
  echo "━━ Code source : https://github.com/$REPO"
  export DEBIAN_FRONTEND=noninteractive
  command -v git >/dev/null || { apt-get update -q >/dev/null && apt-get install -yq git ca-certificates curl >/dev/null; }
  [ -n "$REF" ] || REF=$( { grep -s '^OPP_REF=' "$DIR/deploy.conf" || true; } | cut -d= -f2)
  REF=${REF:-main}
  gitx() {  # jeton éventuel transmis par GIT_ASKPASS : jamais dans l'URL ni sur le disque
    if [ -z "$TOKEN" ]; then git "$@"; return; fi
    local ask rc; ask=$(mktemp)
    # shellcheck disable=SC2016  # le script d'aide lit le jeton dans son propre environnement
    printf '#!/bin/sh\ncase "$1" in Username*) echo x-access-token ;; *) printf %%s "$OPP_GIT_TOKEN" ;; esac\n' > "$ask"
    chmod 700 "$ask"; GIT_ASKPASS=$ask GIT_TERMINAL_PROMPT=0 git "$@"; rc=$?; rm -f "$ask"; return $rc
  }
  mkdir -p "$DIR"
  if [ ! -d "$DIR/src/.git" ]; then
    echo "   git clone https://github.com/$REPO.git $DIR/src"
    gitx clone -q "https://github.com/$REPO.git" "$DIR/src"
  fi
  git config --global --add safe.directory "$DIR/src" 2>/dev/null || true
  git -C "$DIR/src" remote set-url origin "https://github.com/$REPO.git"
  gitx -C "$DIR/src" fetch -q --tags --force origin
  gitx -C "$DIR/src" fetch -q origin "$REF" 2>/dev/null || true
  if git -C "$DIR/src" rev-parse -q --verify "origin/$REF" >/dev/null; then
    git -C "$DIR/src" checkout -q -B "$REF" "origin/$REF"
  else
    git -C "$DIR/src" -c advice.detachedHead=false checkout -q "$REF"
  fi
  echo "   version $(git -C "$DIR/src" log -1 --format='%h — %s')"
  export OPP_REEXEC=1
  exec bash "$DIR/src/install.sh" "${ARGS[@]}" --ref "$REF" --dir "$DIR"
fi

SRC=$SELF_DIR
[ "$SRC" = "$DIR/src" ] || { echo "Installateur attendu dans $DIR/src"; exit 1; }
export OPP_DIR=$DIR
# shellcheck source=deploy/scripts/lib.sh
. "$SRC/deploy/scripts/lib.sh"

# ------------------------------------------------------------------------------ journal ---
mkdir -p "$OPP_LOG_DIR" && chmod 750 "$OPP_LOG_DIR"
LOG="$OPP_LOG_DIR/install-$(date -u +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
# shellcheck disable=SC2329  # appelée par le piège ERR
on_error() {
  [ -n "${FAILED:-}" ] && return; FAILED=1
  err "Échec à la ligne $1. Journal complet : $LOG"
  err "Corrigez la cause puis relancez la même commande : l'installation reprend là où elle s'est arrêtée."
}
trap 'on_error $LINENO' ERR

# ------------------------------------------------------------------------ assistant ---
ask() {  # ask VARIABLE "Question" [défaut]
  local var=$1 q=$2 def=${3:-} reply
  [ -n "${!var}" ] && return 0
  if [ "$YES" = 1 ] || [ ! -r /dev/tty ]; then printf -v "$var" '%s' "$def"; return 0; fi
  read -r -p "  $q${def:+ [$def]} : " reply < /dev/tty || true
  printf -v "$var" '%s' "${reply:-$def}"
}
# Une réinstallation reprend les réglages existants
if [ -f "$DIR/.env" ]; then
  DOMAIN=${DOMAIN:-$(get_kv "$DIR/.env" OPP_DOMAIN)}
  EMAIL=${EMAIL:-$(get_kv "$DIR/.env" ACME_EMAIL)}
fi
load_conf
[ -n "$REF" ] || REF=$OPP_REF
[ -n "$IMAGE_SOURCE" ] || IMAGE_SOURCE=$OPP_IMAGE_SOURCE
step "Opportora — installation tout-en-un"
ask DOMAIN "Domaine principal (ex. opportora.com)"
ask EMAIL "E-mail de l'exploitant (certificats, alertes)"
[ -n "$DOMAIN" ] && [ -n "$EMAIL" ] || die "--domain et --email sont obligatoires (voir --help)."
[[ "$DOMAIN" =~ ^[a-z0-9.-]+$ ]] || die "Domaine invalide : $DOMAIN"
[[ "$EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || die "E-mail invalide : $EMAIL"
case "$IMAGE_SOURCE" in auto|ghcr|build) ;; *) die "--image-source : auto, ghcr ou build" ;; esac
ADMIN=${ADMIN:-$EMAIL}
[ -z "$ENV_FILE" ] || [ -f "$ENV_FILE" ] || die "Fichier introuvable : $ENV_FILE"

# --------------------------------------------------------------- vérifications préalables ---
step "1/8 Vérifications préalables"
. /etc/os-release 2>/dev/null || true
case "${ID:-}-${VERSION_ID:-}" in
  ubuntu-22.04|ubuntu-24.04|debian-12) ok "Système : ${PRETTY_NAME}" ;;
  *) warn "Système non testé : ${PRETTY_NAME:-inconnu} (pris en charge : Ubuntu 22.04/24.04, Debian 12)" ;;
esac
case "$(uname -m)" in x86_64|aarch64) ok "Architecture : $(uname -m)" ;; *) die "Architecture non prise en charge : $(uname -m)" ;; esac
MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
if [ "$MEM_MB" -lt 1800 ]; then die "Mémoire insuffisante : ${MEM_MB} Mo (4 Go recommandés)"
elif [ "$MEM_MB" -lt 3500 ]; then warn "Mémoire : ${MEM_MB} Mo. 4 Go recommandés (8 Go avec DeerFlow)"
else ok "Mémoire : ${MEM_MB} Mo"; fi
DISK_GB=$(df -BG --output=avail "$(dirname "$DIR")" 2>/dev/null | tail -1 | tr -dc 0-9)
[ "${DISK_GB:-0}" -ge 10 ] || die "Espace disque insuffisant : ${DISK_GB:-0} Go libres (20 Go recommandés)"
if [ "$DISK_GB" -lt 20 ]; then warn "Disque : ${DISK_GB} Go libres (20 Go recommandés)"; else ok "Disque : ${DISK_GB} Go libres"; fi
port_holder() {  # processus qui écoute sur le port, vide si le port est libre
  if command -v ss >/dev/null; then
    { ss -ltnpH "sport = :$1" 2>/dev/null || true; } | awk '{print $NF}' | head -1
  elif (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; then
    echo "un autre service"
  fi
}
if command -v docker >/dev/null && docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^opportora-caddy'; then
  ok "Ports 80 et 443 : déjà servis par Opportora"
else
  for port in 80 443; do
    holder=$(port_holder "$port")
    if [ -n "$holder" ] && ! printf '%s' "$holder" | grep -q docker; then
      die "Le port $port est déjà utilisé ($holder). Arrêtez ce service (ex. systemctl disable --now apache2 nginx)."
    fi
  done
  ok "Ports 80 et 443 disponibles"
fi
if GIT_HTTP_LOW_SPEED_LIMIT=1000 GIT_HTTP_LOW_SPEED_TIME=20 git_auth -C "$SRC" ls-remote -q origin HEAD >/dev/null 2>&1; then ok "Accès au dépôt GitHub"
else die "Pas d'accès au dépôt GitHub depuis ce serveur (réseau, pare-feu sortant ou jeton)."; fi
PUBLIC_IP=$(curl -fsS --max-time 8 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')
if [ "$DOMAIN" != localhost ]; then
  RESOLVED=$(getent ahostsv4 "$DOMAIN" 2>/dev/null | awk 'NR==1 {print $1}')
  if [ "$RESOLVED" = "$PUBLIC_IP" ]; then ok "DNS : $DOMAIN → $PUBLIC_IP"
  else warn "DNS : $DOMAIN → ${RESOLVED:-non résolu} (attendu : $PUBLIC_IP). Le certificat HTTPS sera obtenu dès que le DNS pointera ici."; fi
fi
[ "$CHECK_ONLY" = 1 ] && { ok "Vérifications terminées."; exit 0; }

# ------------------------------------------------------------------------- serveur ---
step "2/8 Préparation et sécurisation du serveur"
BOOT_ARGS=(--domain "$DOMAIN")
[ "$HARDEN" = 1 ] || BOOT_ARGS+=(--skip-hardening)
bash "$SRC/deploy/scripts/bootstrap_vps.sh" "${BOOT_ARGS[@]}"

# ------------------------------------------------------------------------- sources ---
step "3/8 Code source ($REPO @ $REF)"
SHA=$(git -C "$SRC" rev-parse HEAD)
ok "Version $(git -C "$SRC" log -1 --format='%h — %s (%cd)' --date=short)"

# ------------------------------------------------------------------- configuration ---
step "4/8 Configuration"
OPP_REPO=$REPO OPP_REF=$REF OPP_IMAGE_SOURCE=$IMAGE_SOURCE
[ "$AUTO_UPDATE" = 1 ] && OPP_AUTO_UPDATE=on
save_conf
sync_files
ENV=$DIR/.env
NEW_ENV=0
if [ ! -f "$ENV" ]; then cp "$DIR/src/.env.example" "$ENV"; NEW_ENV=1; fi
chmod 600 "$ENV"
# shellcheck disable=SC2094  # lecture de $ENV_FILE, écriture de $ENV : fichiers distincts
if [ -n "$ENV_FILE" ]; then  # reprise des clés fournies (les secrets déjà générés ne sont pas écrasés)
  while IFS= read -r line; do
    case "$line" in ""|\#*) continue ;; esac
    key=${line%%=*}; [[ "$key" =~ ^[A-Z_][A-Z0-9_]*$ ]] || continue
    case "$key" in OPP_SECRET_KEY|POSTGRES_PASSWORD|REDIS_PASSWORD|BACKUP_PASSPHRASE)
      [ -n "$(get_kv "$ENV" "$key")" ] && [ "$(get_kv "$ENV" "$key")" != changez-moi ] && continue ;; esac
    set_kv "$ENV" "$key" "$(get_kv "$ENV_FILE" "$key")"
  done < "$ENV_FILE"
  ok "Clés reprises de $ENV_FILE"
fi
set_kv "$ENV" OPP_ENVIRONMENT production
set_kv "$ENV" OPP_DOMAIN "$DOMAIN"
set_kv "$ENV" ACME_EMAIL "$EMAIL"
set_kv "$ENV" OPP_BASE_URL "https://$DOMAIN"
set_kv_if_empty "$ENV" OPP_ADMIN_EMAIL "$EMAIL"
set_kv_if_empty "$ENV" OPP_SECRET_KEY "$(gen_secret 64)"
set_kv_if_empty "$ENV" POSTGRES_PASSWORD "$(gen_secret 32)"
set_kv_if_empty "$ENV" REDIS_PASSWORD "$(gen_secret 32)"
set_kv_if_empty "$ENV" BACKUP_PASSPHRASE "$(gen_secret 48)"
[ -n "$ADMIN_IPS" ] && set_kv "$ENV" ADMIN_ALLOW_IPS "$ADMIN_IPS"
[ -n "$(get_kv "$ENV" ADMIN_ALLOW_IPS)" ] || set_kv "$ENV" ADMIN_ALLOW_IPS "0.0.0.0/0 ::/0"
[ -n "$(get_kv "$ENV" OPP_DEERFLOW_TOKEN)" ] && [ "$(get_kv "$ENV" OPP_DEERFLOW_TOKEN)" = "dfp_..." ] && set_kv "$ENV" OPP_DEERFLOW_TOKEN ""
chown -R deploy:deploy "$DIR"
chmod 600 "$ENV"
ln -sf "$DIR/scripts/opportora" /usr/local/bin/opportora
ok "Fichier de configuration $ENV (secrets générés, droits 600)"

# ----------------------------------------------------------------------- image ---
step "5/8 Image de l'application"
if [ -n "$TOKEN" ] && [ "$IMAGE_SOURCE" != build ]; then
  printf '%s' "$TOKEN" | docker login ghcr.io -u x-access-token --password-stdin >/dev/null 2>&1 || true
fi
IMAGE=$(resolve_image "$SHA" "$IMAGE_SOURCE")
[ -n "$TOKEN" ] && docker logout ghcr.io >/dev/null 2>&1 || true
ok "Image : $IMAGE"

# ------------------------------------------------------------------- déploiement ---
step "6/8 Démarrage, migrations et contrôle de santé"
sudo -u deploy OPP_DIR="$DIR" bash "$DIR/scripts/deploy.sh" "$IMAGE" "$SHA"

# --------------------------------------------------------------- mise en service ---
step "7/8 Mise en service"
CREDS=/root/opportora-identifiants.txt
ADMIN_OUT=$(OPP_DIR="$DIR" compose exec -T web python -m app.manage create-admin "$ADMIN" --country "$ADMIN_COUNTRY" 2>&1 || true)
printf '%s\n' "$ADMIN_OUT" | sed 's/^/  /'
if printf '%s' "$ADMIN_OUT" | grep -q "Mot de passe provisoire"; then
  umask 077
  { echo "Opportora — identifiants créés le $(date -u +%F)"; echo "Administrateur : $ADMIN"
    printf '%s\n' "$ADMIN_OUT" | grep "Mot de passe provisoire"; } > "$CREDS"
fi
# Tâches planifiées : sauvegarde chaque nuit, bilan de santé chaque matin, mise à jour si activée
OPP_DIR="$DIR" "$DIR/scripts/opportora" cron-install >/dev/null
ok "Sauvegarde 03:30 UTC, bilan de santé 06:45 UTC$([ "${OPP_AUTO_UPDATE}" = on ] && echo ", mise à jour automatique 04:15 UTC")"
# Première sauvegarde tout de suite : le serveur n'attend pas la nuit pour avoir un point de restauration
if [ -z "$(find "$DIR/backups" -maxdepth 1 -name '*.enc' -print -quit 2>/dev/null)" ]; then
  if sudo -u deploy OPP_DIR="$DIR" bash "$DIR/scripts/backup.sh" initial >/dev/null; then ok "Sauvegarde initiale effectuée"
  else warn "Sauvegarde initiale impossible : relancez « opportora backup »."; fi
fi
if [ "$DEERFLOW" = 1 ]; then
  sudo -u deploy bash "$DIR/scripts/install_deerflow.sh" || warn "DeerFlow n'a pas pu être installé : relancez « opportora deerflow »."
fi

# --------------------------------------------------------------------- bilan ---
step "8/8 Bilan"
OPP_DIR="$DIR" "$DIR/scripts/opportora" doctor || true
SUMMARY=/root/opportora-installation.txt
umask 077
cat > "$SUMMARY" <<MSG
Opportora — installation du $(date -u '+%F %H:%M UTC')
Version        : $SHA ($IMAGE)
Site           : https://$DOMAIN
Console        : https://$DOMAIN/admin (changez le mot de passe et activez la double authentification d'abord)
Administrateur : $ADMIN — mot de passe provisoire dans $CREDS
Configuration  : $ENV (clés à compléter : « opportora config »)
Journal        : $LOG
MSG
cat "$SUMMARY"
cat <<MSG

${C_OK}✔ Opportora est en ligne.${C_END}
  À faire maintenant :
   1. Copiez HORS du serveur (gestionnaire de mots de passe) :
        • la phrase de chiffrement des sauvegardes : opportora config get BACKUP_PASSPHRASE
        • le mot de passe provisoire administrateur : cat $CREDS   (puis supprimez ce fichier)
   2. Renseignez les clés des services (IA, e-mails, paiements, WhatsApp) : opportora config
   3. Déploiement continu depuis GitHub (facultatif) : opportora github
  Mises à jour : « opportora update » (ou automatiques : « opportora auto-update on »).
  Toutes les commandes : « opportora help ».
MSG
[ "$NEW_ENV" = 1 ] && info "Première installation : relancez cette commande à tout moment pour réparer, elle ne perd aucune donnée."
exit 0
