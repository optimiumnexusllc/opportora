#!/usr/bin/env bash
# Opportora — fonctions communes aux scripts d'installation, de déploiement et de pilotage.
# Ce fichier est « sourcé » : il ne fait rien par lui-même.
# shellcheck disable=SC2034

OPP_DIR=${OPP_DIR:-/opt/opportora}
OPP_LOG_DIR=${OPP_LOG_DIR:-/var/log/opportora}
DEFAULT_REPO=optimiumnexusllc/opportora

# ------------------------------------------------------------------------------ affichage ---
if [ -t 1 ]; then C_OK=$'\033[1;32m' C_WARN=$'\033[1;33m' C_ERR=$'\033[1;31m' C_STEP=$'\033[1;36m' C_DIM=$'\033[2m' C_END=$'\033[0m'
else C_OK="" C_WARN="" C_ERR="" C_STEP="" C_DIM="" C_END=""; fi
step() { printf '\n%s━━ %s%s\n' "$C_STEP" "$*" "$C_END"; }
ok()   { printf '  %s✔%s %s\n' "$C_OK" "$C_END" "$*"; }
warn() { printf '  %s⚠%s %s\n' "$C_WARN" "$C_END" "$*" >&2; }
err()  { printf '  %s✖%s %s\n' "$C_ERR" "$C_END" "$*" >&2; }
die()  { err "$*"; exit 1; }
info() { printf '  %s%s%s\n' "$C_DIM" "$*" "$C_END"; }

# ------------------------------------------------------------------------- fichiers .env ---
# get_kv FICHIER CLÉ : valeur (sans guillemets englobants)
get_kv() {
  local file=$1 key=$2 line
  [ -f "$file" ] || return 0
  line=$(grep -E "^${key}=" "$file" | tail -1 || true)
  line=${line#*=}
  line=${line%%  #*}
  line=${line%"${line##*[![:space:]]}"}
  case "$line" in \"*\") line=${line#\"}; line=${line%\"} ;; \'*\') line=${line#\'}; line=${line%\'} ;; esac
  printf '%s' "$line"
}

# set_kv FICHIER CLÉ VALEUR : remplace ou ajoute la ligne CLÉ=VALEUR (valeur citée si elle contient des espaces)
set_kv() {
  local file=$1 key=$2 value=$3 tmp
  case "$value" in *[[:space:]\#]*) value="\"${value//\"/\\\"}\"" ;; esac
  touch "$file"
  tmp=$(mktemp)
  if grep -qE "^${key}=" "$file"; then
    awk -v k="$key" -v v="$value" 'BEGIN{FS=OFS="="} $1==k && !done {print k "=" v; done=1; next} {print}' "$file" > "$tmp"
  else
    cat "$file" > "$tmp"; printf '%s=%s\n' "$key" "$value" >> "$tmp"
  fi
  cat "$tmp" > "$file"; rm -f "$tmp"
}

# set_kv_if_empty FICHIER CLÉ VALEUR : n'écrase jamais une valeur déjà renseignée (sauf valeurs d'exemple)
set_kv_if_empty() {
  local current
  current=$(get_kv "$1" "$2")
  case "$current" in ""|changez-moi|dfp_...|vous@exemple.com) set_kv "$1" "$2" "$3" ;; esac
}

gen_secret() { openssl rand -base64 96 | tr -dc 'A-Za-z0-9' | head -c "${1:-48}"; }

# ------------------------------------------------------------------------------ Docker ---
compose() {
  (cd "$OPP_DIR" && OPP_IMAGE=${OPP_IMAGE:-$(cat .current_image 2>/dev/null || echo opportora:absente)} \
    docker compose -f docker-compose.prod.yml --env-file .env "$@")
}

# ------------------------------------------------------------------------------ Git ---
# Accès Git en lecture : dépôt public sans authentification, dépôt privé avec un jeton passé
# par GIT_ASKPASS (jamais dans l'URL, jamais écrit sur le disque, invisible dans la liste des processus).
git_auth() {
  local token=${OPP_GIT_TOKEN:-}
  if [ -z "$token" ]; then git "$@"; return; fi
  local askpass
  askpass=$(mktemp)
  # shellcheck disable=SC2016  # le script d'aide lit le jeton dans son propre environnement
  printf '#!/bin/sh\ncase "$1" in Username*) echo x-access-token ;; *) printf %%s "$OPP_GIT_TOKEN" ;; esac\n' > "$askpass"
  chmod 700 "$askpass"
  GIT_ASKPASS=$askpass GIT_TERMINAL_PROMPT=0 git "$@"
  local rc=$?
  rm -f "$askpass"
  return $rc
}

# ------------------------------------------------------------------------- configuration ---
load_conf() {
  OPP_REPO=$DEFAULT_REPO OPP_REF=main OPP_IMAGE_SOURCE=auto OPP_AUTO_UPDATE=off
  # shellcheck disable=SC1091
  [ -f "$OPP_DIR/deploy.conf" ] && . "$OPP_DIR/deploy.conf"
  return 0
}

save_conf() {
  umask 022
  cat > "$OPP_DIR/deploy.conf" <<CONF
# Opportora — réglages de déploiement (sans secret). Modifiables avec « opportora config deploy ».
OPP_REPO=${OPP_REPO}
OPP_REF=${OPP_REF}
OPP_IMAGE_SOURCE=${OPP_IMAGE_SOURCE}
OPP_AUTO_UPDATE=${OPP_AUTO_UPDATE}
CONF
}

# ------------------------------------------------------------------------------ images ---
# ghcr_image SHA : nom de l'image publiée par GitHub Actions pour ce commit
ghcr_image() { printf 'ghcr.io/%s:%s' "$(printf '%s' "$OPP_REPO" | tr '[:upper:]' '[:lower:]')" "${1:0:12}"; }

# ci_passed SHA : vrai si toutes les vérifications GitHub de ce commit ont réussi (dépôt public : API sans jeton)
ci_passed() {
  local sha=$1 json
  json=$(curl -fsS --max-time 20 -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/$OPP_REPO/commits/$sha/check-runs?per_page=100" 2>/dev/null) || return 2
  printf '%s' "$json" | jq -e '
    (.check_runs | length) > 0
    and all(.check_runs[]; .status == "completed" and (.conclusion == "success" or .conclusion == "skipped" or .conclusion == "neutral"))
  ' >/dev/null
}

# resolve_image SHA [mode] : prépare l'image du commit et l'écrit sur la sortie standard
#   ghcr  : télécharge l'image publiée par GitHub Actions (testée et analysée par la CI)
#   build : construit l'image sur le serveur
#   auto  : ghcr si disponible, sinon construction
resolve_image() {
  local sha=$1 mode=${2:-$OPP_IMAGE_SOURCE} image
  image=$(ghcr_image "$sha")
  if [ "$mode" != build ]; then
    if docker image inspect "$image" >/dev/null 2>&1 || docker pull -q "$image" >/dev/null 2>&1; then
      printf '%s' "$image"; return 0
    fi
    [ "$mode" = ghcr ] && { err "Image $image introuvable sur GHCR."; return 1; }
    info "Image $image non disponible : construction sur le serveur." >&2
  fi
  image="opportora:${sha:0:12}"
  if ! docker image inspect "$image" >/dev/null 2>&1; then
    docker build --pull -q -t "$image" --build-arg GIT_SHA="$sha" "$OPP_DIR/src" >&2 || return 1
  fi
  printf '%s' "$image"
}

# put SOURCE DESTINATION MODE : remplacement atomique (un script en cours d'exécution n'est jamais modifié en place)
put() {
  local tmp="$2.new.$$"
  cp "$1" "$tmp" && chmod "$3" "$tmp" && mv -f "$tmp" "$2"
}

# sync_files : installe les fichiers d'exploitation de la version courante des sources
sync_files() {
  local src=$OPP_DIR/src/deploy f
  [ -d "$src" ] || die "Sources introuvables dans $OPP_DIR/src"
  install -d "$OPP_DIR/scripts" "$OPP_DIR/backups"
  put "$src/docker-compose.prod.yml" "$OPP_DIR/docker-compose.prod.yml" 644
  put "$src/Caddyfile" "$OPP_DIR/Caddyfile" 644
  for f in "$src"/scripts/*.sh "$src/scripts/opportora"; do
    put "$f" "$OPP_DIR/scripts/$(basename "$f")" 755
  done
  chmod 700 "$OPP_DIR/backups"
}

http_health() { curl -fsS --max-time 5 "$1" >/dev/null 2>&1; }
