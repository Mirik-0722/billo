#!/usr/bin/env bash
# Billo SaaS platform panel: the operator's page "Firms" at admin.<domain>
# (database platform_admin, module billo_platform).
#
#   scripts/saas/platform.sh init <operator-email>   panel database, operator account, worker token
#   scripts/saas/platform.sh update [modules]        update the panel module (or the given modules of the panel)
#   scripts/saas/platform.sh token                   new worker token (the old one stops working)
#   scripts/saas/platform.sh serve [port]            LOCAL trial server: http://<code>.localhost:<port>
#   scripts/saas/platform.sh stop                    stop the local trial server
#
# After "init" start the worker that runs the queued actions:
#   scripts/saas/worker.py
#
# Environment: BILLO_COMPOSE_DIR  folder of docker-compose.yml, .env, secrets/ (default: this checkout)
#              BILLO_ADDONS_DIR   addons folder that has billo_platform (default: ./addons of the compose folder)
#              BILLO_PLATFORM_CONNECT host:port of Odoo for the worker (the server: 127.0.0.1:8069)
#              BILLO_URL_TEMPLATE address of a firm, %s = code (default https://%s.billo.uz;
#                                 the local trial server uses http://%s.localhost:<port>)
#              BILLO_RUNTIME      "container": the script runs INSIDE the Billo image (Coolify) and
#                                 calls odoo / psql directly (see scripts/saas/tenant.sh)
# Secrets go to secrets/platform.env and secrets/platform-worker.env (mode 600, never in Git).
set -euo pipefail
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
cd "${BILLO_COMPOSE_DIR:-$SCRIPTS/../..}"

ODOO_SERVICE="${ODOO_SERVICE:-odoo}"
PG_SERVICE="${PG_SERVICE:-postgres}"
DB="platform_admin"
URL_TEMPLATE="${BILLO_URL_TEMPLATE:-https://%s.billo.uz}"
ADDONS_DIR="${BILLO_ADDONS_DIR:-$PWD/addons}"
LOCAL_NAME="billo-saas-odoo"

die() { echo "error: $*" >&2; exit 1; }
RUNTIME="${BILLO_RUNTIME:-host}"
[[ "$RUNTIME" == host || "$RUNTIME" == container ]] || die "BILLO_RUNTIME: host or container"
db_exists() {
    local sql="SELECT 1 FROM pg_database WHERE datname = '$DB'" found
    if [[ "$RUNTIME" == container ]]; then
        found="$(PGHOST="${HOST:-postgres}" PGPORT="${PORT:-5432}" PGUSER="${BILLO_PG_ADMIN_USER:-postgres}" \
            PGPASSWORD="${BILLO_PG_ADMIN_PASSWORD:?BILLO_PG_ADMIN_PASSWORD is not set}" psql -d postgres -At -c "$sql")"
    else
        found="$(docker compose exec -T "$PG_SERVICE" sh -c 'psql -U "$POSTGRES_USER" -d postgres -At -c "$1"' _ "$sql")"
    fi
    [[ "$found" == "1" ]]
}
# The database password comes from the container environment and is never printed; the
# private copy of the configuration is removed when the command ends.
ODOO_CONF='umask 077; conf="$(mktemp)"; trap "rm -f \"$conf\"" EXIT
           cp "${ODOO_RC:-/etc/odoo/odoo.conf}" "$conf"; printf "db_password = %s\n" "$PASSWORD" >> "$conf"'
in_odoo() {  # in_odoo [KEY=value…] -- <sh script> [args…]
    local envs=()
    while [[ "$1" != "--" ]]; do envs+=("$1"); shift; done
    shift
    if [[ "$RUNTIME" == container ]]; then
        env ${envs[@]+"${envs[@]}"} sh -c "$@"
    else
        local flags=() pair
        for pair in ${envs[@]+"${envs[@]}"}; do flags+=(-e "$pair"); done
        docker compose run --rm --no-deps -T -v "$ADDONS_DIR:/mnt/extra-addons:ro" ${flags[@]+"${flags[@]}"} \
            --entrypoint sh "$ODOO_SERVICE" -c "$@"
    fi
}
odoo_server() {  # odoo_server <odoo args...>
    in_odoo -- "$ODOO_CONF"'; odoo -c "$conf" -d platform_admin --db-filter="^platform_admin\$" "$@"' _ "$@"
}
odoo_shell() {  # odoo_shell KEY=value...   (python on stdin; the values reach it as environment variables)
    in_odoo "$@" -- "$ODOO_CONF"'; odoo shell -c "$conf" -d platform_admin --db-filter="^platform_admin\$" --no-http --log-level=warn'
}

set_token() {
    local token; token="$(openssl rand -hex 32)"
    local url="${URL_TEMPLATE//%s/admin}" connect="${BILLO_PLATFORM_CONNECT:-}"
    # *.localhost is not resolved by every program: connect to the loopback address
    [[ -z "$connect" && "$url" =~ ^http://admin\.localhost(:[0-9]+)?$ ]] && connect="127.0.0.1${BASH_REMATCH[1]:-:80}"
    mkdir -p secrets && chmod 700 secrets
    (umask 077; printf 'BILLO_PLATFORM_URL=%s\nBILLO_PLATFORM_CONNECT=%s\nBILLO_URL_TEMPLATE=%s\nBILLO_WORKER_TOKEN=%s\n' \
        "$url" "$connect" "$URL_TEMPLATE" "$token" > secrets/platform-worker.env)
    odoo_shell "BILLO_TOKEN=$token" "BILLO_TEMPLATE=$URL_TEMPLATE" "BILLO_URL=$url" >/dev/null <<'PY'
import os
env["billo.platform.worker"].sudo()._set_token(os.environ["BILLO_TOKEN"])
ICP = env["ir.config_parameter"].sudo()
ICP.set_param("billo_platform.url_template", os.environ["BILLO_TEMPLATE"])
ICP.set_param("web.base.url", os.environ["BILLO_URL"])
ICP.set_param("web.base.url.freeze", "True")
env.cr.commit()
PY
    echo "worker token saved in secrets/platform-worker.env"
}

cmd_init() {
    local email="$1"
    [[ "$email" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || die "operator e-mail"
    [[ -f "$ADDONS_DIR/billo_platform/__manifest__.py" ]] || die "no billo_platform in $ADDONS_DIR"
    db_exists && die "$DB already exists (use: update, token)"
    echo "installing $DB (a few minutes)…"
    odoo_server -i billo_platform --without-demo=all --load-language=uz_UZ,ru_RU --stop-after-init --no-http >/dev/null
    local password; password="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
    mkdir -p secrets && chmod 700 secrets
    (umask 077; printf 'URL=%s\nADMIN_LOGIN=%s\nADMIN_PASSWORD=%s\n' "${URL_TEMPLATE//%s/admin}" "$email" "$password" > secrets/platform.env)
    odoo_shell "BILLO_EMAIL=$email" "BILLO_PW=$password" >/dev/null <<'PY'
import os
admin = env.ref("base.user_admin")
admin.write({"login": os.environ["BILLO_EMAIL"], "email": os.environ["BILLO_EMAIL"], "password": os.environ["BILLO_PW"],
             "lang": "uz_UZ", "name": "Billo platforma"})
env.company.name = "Billo"
env.cr.commit()
PY
    set_token
    echo "platform panel: ${URL_TEMPLATE//%s/admin} — operator credentials in secrets/platform.env"
    echo "now start the worker: scripts/saas/worker.py"
}

cmd_serve() {
    local port="${1:-8072}"
    [[ "$port" =~ ^[0-9]{2,5}$ ]] || die "port"
    if docker ps -a --format '{{.Names}}' | grep -qx "$LOCAL_NAME"; then
        docker start "$LOCAL_NAME" >/dev/null
    else
        # Same image, network, data volume and database role as the "odoo" service; only the
        # host -> database rule differs: <code>.localhost opens tenant_<code>, admin.localhost the panel.
        # A trial server: no scheduled jobs at all (--max-cron-threads=0), so it never sends
        # anything outside and never runs the jobs of another database of this PostgreSQL.
        PASSWORD="$(grep '^ODOO_DB_PASSWORD=' .env | cut -d= -f2-)" docker run -d --name "$LOCAL_NAME" \
            --network billo-erp_default -p "127.0.0.1:$port:8069" -e PASSWORD \
            -v billo-erp_odoo_data:/var/lib/odoo -v "$PWD/config/odoo.conf:/etc/odoo/odoo.conf:ro" \
            -v "$ADDONS_DIR:/mnt/extra-addons:ro" --entrypoint sh odoo:19.0 -c '
            umask 077; grep -v -E "^(db_name|dbfilter|list_db) *=" /etc/odoo/odoo.conf > /tmp/o.conf
            printf "dbfilter = ^(tenant|platform)_%%d\$\nlist_db = False\ndb_password = %s\n" "$PASSWORD" >> /tmp/o.conf
            exec odoo -c /tmp/o.conf --max-cron-threads=0' >/dev/null
    fi
    echo "local trial server: http://admin.localhost:$port (firms: http://<code>.localhost:$port)"
}

case "${1:-}" in
    init) [[ $# -eq 2 ]] || die "init <operator-email>"; cmd_init "$2" ;;
    update) db_exists || die "no $DB: run init first"
            [[ "${2:-billo_platform}" =~ ^[a-z0-9_,]+$ ]] || die "update [module,module…]"
            odoo_server -u "${2:-billo_platform}" --i18n-overwrite --stop-after-init --no-http >/dev/null; echo "updated" ;;
    token) db_exists || die "no $DB: run init first"; set_token; echo "restart the worker" ;;
    serve) cmd_serve "${2:-}" ;;
    stop) docker stop "$LOCAL_NAME" >/dev/null && echo "stopped" ;;
    exists) db_exists ;;
    *) sed -n '2,19p' "$0"; exit 1 ;;
esac
