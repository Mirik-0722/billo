#!/usr/bin/env bash
# DEV/TEST ONLY: create Billo role users in a neutralized test database and
# store their generated passwords in .env.test-users (git-ignored).
set -euo pipefail
cd "$(dirname "$0")/.."
db="${1:-}"
if [[ ! "$db" =~ ^[a-zA-Z0-9_]+$ ]]; then
  echo "Usage: bash scripts/seed-test-users.sh billo_test"; exit 1
fi
out="$(docker compose run --rm --no-deps -T odoo odoo shell -d "$db" --no-http --log-level=warn \
  < scripts/seed_test_users.py 2>/dev/null | grep -E '^[A-Z_]+_(LOGIN|PASSWORD)=')"
if [[ -z "$out" ]]; then
  echo "Seeding failed (is '$db' a neutralized test database?)"; exit 1
fi
(umask 077; { echo "# Test users for database $db (generated $(date -u +%FT%TZ))"; echo "TEST_DB=$db"; echo "$out"; } > .env.test-users)
echo "Test users created in $db; credentials saved to .env.test-users"
