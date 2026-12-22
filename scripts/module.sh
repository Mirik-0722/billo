#!/usr/bin/env bash
# Development only: sequential install or upgrade on an existing tenant DB.
set -euo pipefail
cd "$(dirname "$0")/.."
action="${1:-}"
db="${2:-}"
modules="${3:-}"
case "$action" in
  install) flag="-i" ;;
  update) flag="-u" ;;
  *) echo "Usage: bash scripts/module.sh install|update babyshop billo_core"; exit 1 ;;
esac
if [[ ! "$db" =~ ^[a-zA-Z0-9_]+$ || ! "$modules" =~ ^[a-zA-Z0-9_]+(,[a-zA-Z0-9_]+)*$ ]]; then
  echo "Invalid database or module name"; exit 1
fi
docker compose up -d postgres
exists="$(docker compose exec -T postgres psql -U postgres -d postgres -At -v ON_ERROR_STOP=1 -c "SELECT 1 FROM pg_database WHERE datname = '$db'")"
if [[ "$exists" != "1" ]]; then
  echo "Database '$db' not found. Create it first (README, section 2)."; exit 1
fi
echo "DEV ONLY: temporarily stopping the shared Odoo instance (all tenants)."
docker compose stop odoo
trap 'docker compose up -d odoo' EXIT
docker compose run --rm --no-deps odoo odoo -d "$db" "$flag" "$modules" --stop-after-init
