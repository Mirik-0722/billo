#!/bin/bash
# Billo "worker" service (Coolify). At every start it
#   1. waits for PostgreSQL;
#   2. creates the platform panel on the first start (operator password and worker token go
#      to /var/lib/billo/secrets, mode 600);
#   3. brings the databases up to the code of this image: only the modules whose files
#      changed since the last start are updated, every firm is backed up first;
#   4. runs the queue worker of the panel (new firm, block, backup, update …).
#
# BILLO_AUTO_UPDATE   all   (default) panel and every firm
#                     panel only the panel; firms are updated from the panel ("Update all")
#                     off   nothing is updated here
set -euo pipefail
SAAS=/opt/billo/scripts/saas
ROOT="${BILLO_COMPOSE_DIR:-/var/lib/billo}"
STATE="$ROOT/state"
NOW_SUMS=/opt/billo/modules.sha256
cd "$ROOT"
say() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }

: "${BILLO_DOMAIN:?BILLO_DOMAIN is not set (for example billo.uz)}"
export BILLO_URL_TEMPLATE="${BILLO_URL_TEMPLATE:-https://%s.$BILLO_DOMAIN}"
# the worker talks to Odoo inside the Docker network, not through the public address
export BILLO_PLATFORM_CONNECT="${BILLO_PLATFORM_CONNECT:-odoo:8069}"
MODE="${BILLO_AUTO_UPDATE:-all}"
[[ "$MODE" =~ ^(all|panel|off)$ ]] || { echo "error: BILLO_AUTO_UPDATE: all, panel or off" >&2; exit 1; }
mkdir -p "$STATE" secrets backups && chmod 700 "$STATE" secrets backups

say "waiting for PostgreSQL…"
until PGHOST="${HOST:-postgres}" PGPORT="${PORT:-5432}" PGUSER="${BILLO_PG_ADMIN_USER:-postgres}" \
      PGPASSWORD="${BILLO_PG_ADMIN_PASSWORD:?BILLO_PG_ADMIN_PASSWORD is not set}" psql -d postgres -Atc 'SELECT 1' >/dev/null 2>&1; do
    sleep 2
done

if ! "$SAAS/platform.sh" exists; then
    : "${BILLO_OPERATOR_EMAIL:?BILLO_OPERATOR_EMAIL is not set (the first operator of the panel)}"
    say "first start: creating the platform panel"
    "$SAAS/platform.sh" init "$BILLO_OPERATOR_EMAIL"
    cp "$NOW_SUMS" "$STATE/applied.sha256"   # a new database already has the code of this image
    say "operator sign-in: $ROOT/secrets/platform.env (read it in the terminal of this container)"
elif [[ ! -s secrets/platform-worker.env ]]; then
    say "no worker token in the secrets volume: writing a new one"
    "$SAAS/platform.sh" token
fi

# modules whose files differ from what the databases were last brought to
changed="$(comm -13 <(sort "$STATE/applied.sha256" 2>/dev/null || true) <(sort "$NOW_SUMS") | cut -d' ' -f1 | paste -sd, -)"
if [[ -z "$changed" ]]; then
    say "modules unchanged since the last start: nothing to update"
elif [[ "$MODE" == off ]]; then
    say "changed modules (BILLO_AUTO_UPDATE=off, not updated here): $changed"
else
    ok=1
    say "changed modules: $changed"
    say "updating the panel"
    "$SAAS/platform.sh" update "$changed" || { ok=0; say "panel: FAILED"; }
    if [[ "$MODE" == all ]]; then
        say "updating the firms one by one (a backup first each)"
        "$SAAS/tenant.sh" update --all "$changed" 2>&1 | tee "$STATE/last-update.log" || ok=0
        if grep -q "FAILED" "$STATE/last-update.log"; then ok=0; fi
    else
        say "firms are not updated here (BILLO_AUTO_UPDATE=panel): use \"Update all\" in the panel"
    fi
    if (( ok )); then
        cp "$NOW_SUMS" "$STATE/applied.sha256"
        say "update finished"
    else
        say "update had failures: it is tried again at the next start (logs: $ROOT/backups/tenants/<code>/)"
    fi
fi

say "starting the queue worker"
exec python3 "$SAAS/worker.py"
