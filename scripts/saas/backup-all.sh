#!/usr/bin/env bash
# Billo SaaS: one backup of the platform panel and of every firm.
#
#   scripts/saas/backup-all.sh
#
# Firms go to backups/tenants/<code>/<time>/ (scripts/saas/tenant.sh backup), the panel
# database to backups/platform/<time>/. One firm that fails does not stop the others;
# the exit code is 1 if anything failed.
#
# Environment: BILLO_COMPOSE_DIR       folder of docker-compose.yml and backups/ (default: this checkout)
#              BILLO_BACKUP_KEEP_DAYS  0 (default) keeps every backup. N > 0 removes the nightly
#                                      backups older than N days, but never the newest one of a firm.
# Copy backups/ to another machine as well: a backup on the same disk does not survive the disk.
set -uo pipefail
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
cd "${BILLO_COMPOSE_DIR:-$SCRIPTS/../..}" || exit 1
PG_SERVICE="${PG_SERVICE:-postgres}"
KEEP="${BILLO_BACKUP_KEEP_DAYS:-0}"
[[ "$KEEP" =~ ^[0-9]+$ ]] || { echo "error: BILLO_BACKUP_KEEP_DAYS" >&2; exit 1; }
STAMP='20[0-9][0-9][01][0-9][0-3][0-9]-[0-2][0-9][0-5][0-9][0-5][0-9]'
failed=0
say() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }
RUNTIME="${BILLO_RUNTIME:-host}"   # "container": inside the Billo image (Coolify), see tenant.sh
pg() {  # pg <psql|pg_dump> <args…>: the tool as the PostgreSQL administrator
    if [[ "$RUNTIME" == container ]]; then
        PGHOST="${HOST:-postgres}" PGPORT="${PORT:-5432}" PGUSER="${BILLO_PG_ADMIN_USER:-postgres}" \
            PGPASSWORD="${BILLO_PG_ADMIN_PASSWORD:-}" "$@"
    else
        docker compose exec -T "$PG_SERVICE" sh -c 'tool="$1"; shift; exec "$tool" -U "$POSTGRES_USER" "$@"' _ "$@"
    fi
}
query() { pg psql -d postgres -At -c "$1"; }

if [[ "$(query "SELECT 1 FROM pg_database WHERE datname = 'platform_admin'")" == "1" ]]; then
    dir="backups/platform/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$dir" && chmod 700 backups backups/platform "$dir"
    if (umask 077; pg pg_dump -Fc platform_admin > "$dir/platform_admin.dump") \
        && [[ -s "$dir/platform_admin.dump" ]]; then
        (cd "$dir" && shasum -a 256 ./*.dump > SHA256SUMS)
        say "panel: $dir"
    else
        say "panel: FAILED"; failed=1
    fi
fi

for db in $(query "SELECT datname FROM pg_database WHERE datname ~ '^tenant_[a-z0-9]+\$' AND datallowconn ORDER BY 1"); do
    code="${db#tenant_}"
    if dir="$("$SCRIPTS/tenant.sh" backup "$code" 2>&1 | tail -1)" && [[ -s "$dir/$db.dump" ]]; then
        say "$code: $dir"
    else
        say "$code: FAILED"; failed=1
    fi
done

if (( KEEP > 0 )); then
    for parent in backups/platform backups/tenants/*/; do
        [[ -d "$parent" ]] || continue
        newest="$(find "$parent" -mindepth 1 -maxdepth 1 -type d -name "$STAMP" | sort | tail -1)"
        find "$parent" -mindepth 1 -maxdepth 1 -type d -name "$STAMP" -mtime "+$KEEP" | while read -r old; do
            [[ "$old" == "$newest" ]] && continue
            find "$old" -maxdepth 1 -type f -delete && rmdir "$old" && say "removed (older than $KEEP days): $old"
        done
    done
fi
exit "$failed"
