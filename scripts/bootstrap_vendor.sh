#!/usr/bin/env bash
# Clone Browser-Use et DeerFlow aux versions testées avec SikaTenders.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p vendor
clone() { # dossier dépôt commit
  if [ ! -d "vendor/$1/.git" ]; then git clone https://github.com/$2.git "vendor/$1"; fi
  git -C "vendor/$1" fetch --depth 1 origin "$3" && git -C "vendor/$1" checkout -q "$3"
}
clone browser-use browser-use/browser-use b9e14693e63f32154d30ba1959d7f83ac35800ab
clone deer-flow   bytedance/deer-flow     28143a34a77dc116a0b78dc1f37d955568eb189c
echo "✔ Dépôts clonés dans vendor/"
echo "DeerFlow : cd vendor/deer-flow && make setup && make docker-start   (port 2026)"
echo "Puis créez un jeton PAT DeerFlow et placez-le dans SIKA_DEERFLOW_TOKEN"
