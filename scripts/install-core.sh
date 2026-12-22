#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -ne 1 ]]; then
  echo "Usage: bash scripts/install-core.sh babyshop"; exit 1
fi
bash scripts/module.sh install "$1" billo_core
