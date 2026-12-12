#!/usr/bin/env bash
# Installe DeerFlow (moteur d'analyse) sur le même VPS, joignable uniquement par les conteneurs SikaTenders.
set -euo pipefail
DIR=/opt/deer-flow
COMMIT=28143a34a77dc116a0b78dc1f37d955568eb189c
[ -d "$DIR/.git" ] || git clone https://github.com/bytedance/deer-flow.git "$DIR"
git -C "$DIR" fetch --depth 1 origin "$COMMIT" && git -C "$DIR" checkout -q "$COMMIT"
cd "$DIR"
# Écoute sur la passerelle Docker (172.17.0.1) : invisible depuis Internet, visible des conteneurs.
grep -q '^BIND_HOST=' .env 2>/dev/null || echo "BIND_HOST=172.17.0.1" >> .env
echo "Assistant de configuration DeerFlow (choix du modèle et des clés) :"
make setup
make docker-start
cat <<MSG

DeerFlow tourne sur http://172.17.0.1:2026
1. Ouvrez un tunnel :  ssh -L 2026:172.17.0.1:2026 deploy@<ip-du-vps>  puis http://localhost:2026
2. Créez un compte, puis un jeton d'accès personnel (PAT).
3. Dans /opt/sikatenders/.env :
     SIKA_ANALYZER_MODE=deerflow
     SIKA_DEERFLOW_URL=http://host.docker.internal:2026
     SIKA_DEERFLOW_TOKEN=dfp_...
4. Redémarrez : cd /opt/sikatenders && SIKA_IMAGE=\$(cat .current_image) docker compose -f docker-compose.prod.yml up -d
MSG
