#!/bin/bash
# CI: a fresh database made the way a new firm gets one (country first, see
# scripts/saas/country.py), every Billo module installed, all their tests run.
# Runs inside the Billo image next to an empty PostgreSQL (HOST / USER / PASSWORD).
#   ci-test.sh [database]      exit 0 only when every test passed and the log has no error
set -euo pipefail
DB="${1:-billo_ci}"
LOG="${BILLO_CI_LOG:-/tmp/odoo-ci.log}"
umask 077
conf="$(mktemp)"; trap 'rm -f "$conf"' EXIT
cp "${ODOO_RC:-/etc/odoo/odoo.conf}" "$conf"; printf 'db_password = %s\n' "$PASSWORD" >> "$conf"
run() { odoo -c "$conf" -d "$DB" --db-filter="^$DB\$" --workers 0 --max-cron-threads=0 "$@"; }

MODULES="$(cd /mnt/extra-addons && for m in */; do [ -f "$m/__manifest__.py" ] && printf '%s,' "${m%/}"; done | sed 's/,$//')"
TAGS="$(sed 's#[^,][^,]*#/&#g' <<<"$MODULES")"
echo "modules: $MODULES"

echo "== base"
run -i base --without-demo=all --load-language=uz_UZ,ru_RU --stop-after-init --no-http > "$LOG" 2>&1
echo "== country ${BILLO_COUNTRY:-UZ}"
odoo shell -c "$conf" -d "$DB" --db-filter="^$DB\$" --no-http < /opt/billo/scripts/saas/country.py >> "$LOG" 2>&1
echo "== modules and tests"
rc=0
run -i "$MODULES" --without-demo=all --load-language=uz_UZ,ru_RU --test-tags "$TAGS" \
    --stop-after-init --http-port 8079 >> "$LOG" 2>&1 || rc=$?

grep -E 'odoo\.tests\.stats: ' "$LOG" | sed -E 's/^.*odoo\.tests\.stats: /   /' || true
grep -E ' (ERROR|CRITICAL) ' "$LOG" | cut -c1-300 || true
result="$(grep -E 'odoo\.tests\.result: ' "$LOG" | tail -1 | sed -E 's/^.*odoo\.tests\.result: //')"
echo "result: ${result:-no tests ran}"
(( rc == 0 )) || { echo "odoo exited with $rc"; exit 1; }
grep -qE '^0 failed, 0 error\(s\) of [1-9]' <<<"$result" || { echo "the tests did not all pass"; exit 1; }
if grep -qE ' (ERROR|CRITICAL) ' "$LOG"; then echo "errors in the log"; exit 1; fi
echo "all tests passed"
