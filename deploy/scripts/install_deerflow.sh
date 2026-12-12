#!/usr/bin/env bash
# Installe DeerFlow (analyse approfondie des dossiers) sur le même serveur, joignable uniquement par les
# conteneurs Opportora. Lancé par « opportora deerflow » ou « install.sh --with-deerflow ».
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export OPP_DIR=${OPP_DIR:-$(cd "$HERE/.." && pwd)}
# shellcheck source=lib.sh
. "$HERE/lib.sh"
DIR=${DEERFLOW_DIR:-$HOME/deer-flow}
COMMIT=28143a34a77dc116a0b78dc1f37d955568eb189c   # version épinglée et vérifiée
step "DeerFlow"
[ -d "$DIR/.git" ] || git clone -q https://github.com/bytedance/deer-flow.git "$DIR"
git -C "$DIR" fetch -q --depth 1 origin "$COMMIT" && git -C "$DIR" -c advice.detachedHead=false checkout -q "$COMMIT"
cd "$DIR"
# Écoute sur la passerelle Docker (172.17.0.1) : invisible depuis Internet, visible des conteneurs.
grep -q '^BIND_HOST=' .env 2>/dev/null || echo "BIND_HOST=172.17.0.1" >> .env
if [ -t 0 ]; then
  info "Assistant de configuration DeerFlow (choix du modèle et des clés) :"
  make setup
else
  warn "Pas de terminal : configurez DeerFlow plus tard avec « cd $DIR && make setup »."
fi
make docker-start
set_kv "$OPP_DIR/.env" OPP_DEERFLOW_URL "http://host.docker.internal:2026"
ok "DeerFlow tourne sur http://172.17.0.1:2026"
cat <<MSG

  Dernière étape, depuis votre ordinateur :
   1. Tunnel :  ssh -L 2026:172.17.0.1:2026 deploy@<ip-du-serveur>   puis ouvrez http://localhost:2026
   2. Créez un compte, puis un jeton d'accès personnel (PAT).
   3. Sur le serveur :  opportora config set OPP_DEERFLOW_TOKEN dfp_votre_jeton
  L'analyse passe alors automatiquement à DeerFlow (OPP_ANALYZER_MODE=auto).
MSG
