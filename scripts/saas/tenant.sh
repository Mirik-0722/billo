#!/usr/bin/env bash
# Billo SaaS: one database (and filestore) per customer.
#
#   scripts/saas/tenant.sh create  <code> <admin-email>   new empty database from the Billo modules
#   scripts/saas/tenant.sh block   <code> [reason]        nobody of the tenant can sign in
#   scripts/saas/tenant.sh unblock <code>
#   scripts/saas/tenant.sh archive <code>                 backup, then block for good (never deletes)
#   scripts/saas/tenant.sh backup  <code>                 pg_dump + filestore into backups/tenants/<code>/<time>/
#   scripts/saas/tenant.sh restore <code> <backup-dir> --yes
#                                                          the current database is kept as tenant_<code>_pre_<time>
#   scripts/saas/tenant.sh import  <code> <source-db> [--live]
#                                                          an existing Billo database becomes tenant <code>: a COPY,
#                                                          the source is only read. Without --live the copy cannot
#                                                          send anything outside (mail, Telegram, fiscal, terminals off)
#   scripts/saas/tenant.sh import-file <code> <dump> [filestore.tgz] [--live]
#                                                          the same from files: moving a database from another server
#   scripts/saas/tenant.sh update  <code>|--all [modules]  update the Billo modules database by database
#   scripts/saas/tenant.sh list
#
# The database of tenant <code> is "tenant_<code>"; with dbfilter = ^(tenant|platform)_%d$ the host
# <code>.billo.uz opens only that database. A new tenant never starts from another
# customer's database: it is installed from the modules (no demo data).
# Nothing here drops a database. Secrets are written to secrets/tenants/<code>.env (mode 600).
#
# Environment: BILLO_COMPOSE_DIR  folder of docker-compose.yml, .env, secrets/ and backups/
#                                 (default: this checkout)
#              BILLO_URL_TEMPLATE address of a tenant, %s = code (default https://%s.$BILLO_DOMAIN)
#              BILLO_COMPANY_NAME name of the firm for "create" (default: the code)
#              BILLO_COUNTRY      country of a new firm (default UZ): its currency and chart of accounts
#              BILLO_RUNTIME      "container": the script runs INSIDE the Billo image (Coolify, the
#                                 worker service) and calls odoo / psql directly; PostgreSQL is reached
#                                 over the network as BILLO_PG_ADMIN_USER / BILLO_PG_ADMIN_PASSWORD.
#                                 Default "host": the commands go through "docker compose".
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "${BILLO_COMPOSE_DIR:-$HERE/../..}"

ODOO_SERVICE="${ODOO_SERVICE:-odoo}"
PG_SERVICE="${PG_SERVICE:-postgres}"
MODULES="${BILLO_MODULES:-billo_saas,billo_core,billo_brand,billo_web,billo_branch,billo_staff,billo_product,billo_inventory,billo_dashboard,billo_crm,billo_pos,billo_kitchen,billo_loyalty,billo_integrations,billo_terminal,billo_pay,billo_fiscal,billo_telegram,billo_accounting,billo_1c}"
DOMAIN="${BILLO_DOMAIN:-billo.uz}"
URL_TEMPLATE="${BILLO_URL_TEMPLATE:-https://%s.$DOMAIN}"
url_of() { echo "${URL_TEMPLATE//%s/$1}"; }

die() { echo "error: $*" >&2; exit 1; }
code_ok() { [[ "$1" =~ ^[a-z][a-z0-9]{1,30}$ ]] || die "tenant code: lowercase letters and digits, 2–31 characters"; }
db_of() { echo "tenant_$1"; }

RUNTIME="${BILLO_RUNTIME:-host}"
[[ "$RUNTIME" == host || "$RUNTIME" == container ]] || die "BILLO_RUNTIME: host or container"
ODOO_CONF="${ODOO_RC:-/etc/odoo/odoo.conf}"

pg() {  # pg <psql|pg_dump|pg_restore> <args…>: the tool as the PostgreSQL administrator
    if [[ "$RUNTIME" == container ]]; then
        PGHOST="${HOST:-postgres}" PGPORT="${PORT:-5432}" PGUSER="${BILLO_PG_ADMIN_USER:-postgres}" \
            PGPASSWORD="${BILLO_PG_ADMIN_PASSWORD:?BILLO_PG_ADMIN_PASSWORD is not set}" "$@"
    else
        docker compose exec -T "$PG_SERVICE" sh -c 'tool="$1"; shift; exec "$tool" -U "$POSTGRES_USER" "$@"' _ "$@"
    fi
}
in_odoo() {  # in_odoo [KEY=value…] -- <sh script> [args…]: a shell that has the Odoo program and its data volume
    local envs=()
    while [[ "$1" != "--" ]]; do envs+=("$1"); shift; done
    shift
    if [[ "$RUNTIME" == container ]]; then
        env ${envs[@]+"${envs[@]}"} BILLO_ODOO_CONF="$ODOO_CONF" sh -c "$@"
    else
        local flags=() pair
        for pair in ${envs[@]+"${envs[@]}"}; do flags+=(-e "$pair"); done
        docker compose run --rm --no-deps -T ${flags[@]+"${flags[@]}"} -e BILLO_ODOO_CONF=/etc/odoo/odoo.conf \
            --entrypoint sh "$ODOO_SERVICE" -c "$@"
    fi
}
psql_db() {  # psql_db <db> <sql>
    pg psql -v ON_ERROR_STOP=1 -d "$1" -At -c "$2"
}
db_exists() {
    [[ "$(psql_db postgres "SELECT 1 FROM pg_database WHERE datname = '$1'")" == "1" ]]
}
odoo_run() {  # odoo_run <db> <args...>  (db password from the container environment, never printed)
    local db="$1"; shift
    in_odoo -- '
        umask 077; conf="$(mktemp)"; trap "rm -f \"$conf\"" EXIT
        cp "$BILLO_ODOO_CONF" "$conf"; printf "db_password = %s\n" "$PASSWORD" >> "$conf"
        db="$1"; shift; odoo -c "$conf" -d "$db" --db-filter="^$db\$" "$@"' _ "$db" "$@"
}
odoo_files() {  # odoo_files <script> [args]: a short-lived container on the Odoo data volume
    local script="$1"; shift
    in_odoo -- "$script" _ "$@"
}
set_state() {  # set_state <code> <state> [reason]
    local db; db="$(db_of "$1")"
    db_exists "$db" || die "no tenant $1"
    local reason="${3:-}"; reason="${reason//\'/}"
    psql_db "$db" "INSERT INTO ir_config_parameter (key, value, create_date, write_date)
                   VALUES ('billo_saas.state', '$2', now(), now())
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, write_date = now();
                   INSERT INTO ir_config_parameter (key, value, create_date, write_date)
                   VALUES ('billo_saas.reason', '$reason', now(), now())
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, write_date = now();
                   INSERT INTO orm_signaling_stable DEFAULT VALUES;
                   INSERT INTO orm_signaling_default DEFAULT VALUES;" >/dev/null
    # the signaling rows make the running Odoo drop its cached parameters; the next request
    # of a signed-in user of a blocked tenant ends the session (billo_saas)
    echo "tenant $1: $2"
}

cmd_create() {
    local code="$1" email="$2"; code_ok "$code"
    [[ "$email" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || die "admin e-mail"
    local db; db="$(db_of "$code")"
    db_exists "$db" && die "$db already exists"
    local country="${BILLO_COUNTRY:-UZ}"
    [[ "$country" =~ ^[A-Za-z]{2}$ ]] || die "BILLO_COUNTRY: a two-letter country code"
    echo "installing $db (several minutes)…"
    # the country first: the accounting module then loads that country's currency and chart of accounts
    # (the languages already here: the first one becomes the language of the firm)
    odoo_run "$db" -i base --without-demo=all --load-language=uz_UZ,ru_RU --stop-after-init --no-http >/dev/null
    in_odoo BILLO_COUNTRY="$country" -- '
        umask 077; conf="$(mktemp)"; trap "rm -f \"$conf\"" EXIT
        cp "$BILLO_ODOO_CONF" "$conf"; printf "db_password = %s\n" "$PASSWORD" >> "$conf"
        odoo shell -c "$conf" -d "$0" --db-filter="^$0\$" --no-http' "$db" < "$HERE/country.py" >/dev/null
    odoo_run "$db" -i "$MODULES" --without-demo=all --load-language=uz_UZ,ru_RU --stop-after-init --no-http >/dev/null
    local password; password="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
    mkdir -p secrets/tenants && chmod 700 secrets secrets/tenants
    local url; url="$(url_of "$code")"
    (umask 077; printf 'TENANT=%s\nDATABASE=%s\nURL=%s\nADMIN_LOGIN=%s\nADMIN_PASSWORD=%s\n' \
        "$code" "$db" "$url" "$email" "$password" > "secrets/tenants/$code.env")
    in_odoo BILLO_TENANT="$code" BILLO_EMAIL="$email" BILLO_PW="$password" \
        BILLO_URL="$url" BILLO_COMPANY_NAME="${BILLO_COMPANY_NAME:-}" -- '
        umask 077; conf="$(mktemp)"; trap "rm -f \"$conf\"" EXIT
        cp "$BILLO_ODOO_CONF" "$conf"; printf "db_password = %s\n" "$PASSWORD" >> "$conf"
        odoo shell -c "$conf" -d "$0" --db-filter="^$0\$" --no-http' "$db" >/dev/null <<'PY'
import os
admin = env.ref("base.user_admin")
admin.write({"login": os.environ["BILLO_EMAIL"], "email": os.environ["BILLO_EMAIL"], "password": os.environ["BILLO_PW"]})
if "billo_must_change_password" in admin._fields:
    # the first password comes from the platform: the administrator sets his own at the first sign-in
    admin.billo_must_change_password = True
if os.environ.get("BILLO_COMPANY_NAME"):
    env.company.name = os.environ["BILLO_COMPANY_NAME"]
ICP = env["ir.config_parameter"].sudo()
ICP.set_param("billo_saas.tenant", os.environ["BILLO_TENANT"])
ICP.set_param("billo_saas.state", "active")
ICP.set_param("web.base.url", os.environ["BILLO_URL"])
ICP.set_param("web.base.url.freeze", "True")
env.cr.commit()
PY
    echo "tenant $code created: $url — admin credentials in secrets/tenants/$code.env"
}

cmd_backup() {
    local code="$1"; code_ok "$code"
    local db; db="$(db_of "$code")"; db_exists "$db" || die "no tenant $code"
    local dir; dir="backups/tenants/$code/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$dir" && chmod 700 "$dir"
    pg pg_dump -Fc "$db" > "$dir/$db.dump"
    odoo_files 'cd /var/lib/odoo/filestore 2>/dev/null && [ -d "$1" ] && tar -czf - "$1" || true' "$db" > "$dir/filestore.tgz"
    (cd "$dir" && shasum -a 256 ./* > SHA256SUMS)
    echo "$dir"
}

cmd_restore() {
    local code="$1" dir="$2" confirm="${3:-}"; code_ok "$code"
    [[ "$confirm" == "--yes" ]] || die "restore replaces the database of $code only; repeat with --yes"
    local db; db="$(db_of "$code")"
    [[ -f "$dir/$db.dump" ]] || die "no $db.dump in $dir"
    (cd "$dir" && shasum -a 256 -c SHA256SUMS >/dev/null) || die "checksum mismatch in $dir"
    local keep; keep="${db}_pre_$(date +%Y%m%d%H%M%S)"
    if db_exists "$db"; then
        psql_db postgres "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$db' AND pid <> pg_backend_pid();" >/dev/null
        psql_db postgres "ALTER DATABASE \"$db\" RENAME TO \"$keep\";" >/dev/null
        odoo_files 'cd /var/lib/odoo/filestore 2>/dev/null && [ -d "$1" ] && mv "$1" "$2" || true' "$db" "$keep"
        # the kept copy is frozen: no sign-in and no scheduled jobs (Odoo skips databases that refuse
        # connections). To look into it: ALTER DATABASE "<name>" ALLOW_CONNECTIONS true;
        psql_db postgres "ALTER DATABASE \"$keep\" ALLOW_CONNECTIONS false;" >/dev/null
        echo "previous database kept as $keep"
    fi
    psql_db postgres "CREATE DATABASE \"$db\" OWNER odoo;" >/dev/null
    pg pg_restore --no-owner --role=odoo -d "$db" < "$dir/$db.dump"
    if [[ -s "$dir/filestore.tgz" ]]; then
        odoo_files 'mkdir -p /var/lib/odoo/filestore && cd /var/lib/odoo/filestore && tar -xzf -' < "$dir/filestore.tgz"
    fi
    echo "tenant $code restored from $dir"
}

finish_import() {  # finish_import <code> <--live|""> <log-dir> <source> [update]: the restored copy becomes a tenant
    local code="$1" mode="$2" dir="$3" src="$4" update="${5:-}"
    local db; db="$(db_of "$code")"
    [[ "$(psql_db "$db" "SELECT 1 FROM ir_module_module WHERE name = 'billo_core' AND state = 'installed'" 2>/dev/null)" == "1" ]] \
        || die "$db is not a Billo database (it is kept, nothing is deleted)"
    local url; url="$(url_of "$code")"
    # the copy is a database of its own: new identity, its own address
    psql_db "$db" "UPDATE ir_config_parameter SET value = gen_random_uuid()::text, write_date = now()
                    WHERE key IN ('database.uuid', 'database.secret');
                   INSERT INTO ir_config_parameter (key, value, create_date, write_date)
                   VALUES ('web.base.url', '$url', now(), now()), ('web.base.url.freeze', 'True', now(), now())
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, write_date = now();" >/dev/null
    if [[ "$mode" != "--live" ]]; then
        local off
        off="$(cat <<'SQL'
DO $do$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['ir_mail_server','fetchmail_server','billo_telegram_bot','billo_fiscal_config','billo_terminal','billo_pay_account'] LOOP
    IF to_regclass(t) IS NOT NULL THEN EXECUTE format('UPDATE %I SET active = false WHERE active', t); END IF;
  END LOOP;
END $do$;
SQL
)"
        psql_db "$db" "$off" >/dev/null
    fi
    echo "adding the SaaS module…"
    local args=(-i billo_saas)
    # a dump of another server may be older than the modules here
    [[ -n "$update" ]] && args+=(-u "$MODULES")
    odoo_run "$db" "${args[@]}" --stop-after-init --no-http > "$dir/install.log" 2>&1 || die "billo_saas did not install: $dir/install.log"
    psql_db "$db" "INSERT INTO ir_config_parameter (key, value, create_date, write_date)
                   VALUES ('billo_saas.tenant', '$code', now(), now())
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, write_date = now();" >/dev/null
    set_state "$code" active >/dev/null
    echo "tenant $code imported from $src: $url — users, passwords and PINs are those of the source"
}

cmd_import() {
    local code="$1" src="$2" mode="${3:-}"; code_ok "$code"
    [[ "$src" =~ ^[a-z][a-z0-9_]{1,62}$ ]] || die "source database name"
    [[ -z "$mode" || "$mode" == "--live" ]] || die "import <code> <source-db> [--live]"
    db_exists "$src" || die "no database $src"
    local db; db="$(db_of "$code")"
    db_exists "$db" && die "$db already exists"
    local dir; dir="backups/tenants/$code/import-$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$dir" && chmod 700 "$dir"
    echo "copying $src to $db (the source is only read)…"
    # a dump file first: a broken dump never becomes a half-filled tenant
    (umask 077; pg pg_dump -Fc "$src" > "$dir/$src.dump")
    [[ -s "$dir/$src.dump" ]] || die "empty dump of $src"
    psql_db postgres "CREATE DATABASE \"$db\" OWNER odoo;" >/dev/null
    pg pg_restore --no-owner --role=odoo -d "$db" < "$dir/$src.dump"
    odoo_files 'cd /var/lib/odoo/filestore 2>/dev/null && [ -d "$1" ] && [ ! -e "$2" ] && cp -a "$1" "$2" || true' "$src" "$db"
    finish_import "$code" "$mode" "$dir" "$src"
}

cmd_import_file() {  # a dump (pg_dump -Fc) and the filestore archive of a Billo database of another server
    local code="$1" dump="$2"; shift 2; code_ok "$code"
    local files="" mode="" arg
    for arg in "$@"; do
        if [[ "$arg" == "--live" ]]; then mode="--live"
        elif [[ -z "$files" ]]; then files="$arg"
        else die "import-file <code> <dump> [filestore.tgz] [--live]"; fi
    done
    [[ -s "$dump" ]] || die "no dump file $dump"
    [[ -z "$files" || -s "$files" ]] || die "no filestore archive $files"
    local db; db="$(db_of "$code")"
    db_exists "$db" && die "$db already exists"
    local dir; dir="backups/tenants/$code/import-$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$dir" && chmod 700 "$dir"
    echo "restoring $dump as ${db}…"
    psql_db postgres "CREATE DATABASE \"$db\" OWNER odoo;" >/dev/null
    pg pg_restore --no-owner --role=odoo -d "$db" < "$dump" \
        || die "pg_restore failed ($db is kept, nothing is deleted)"
    if [[ -n "$files" ]]; then
        # the archive holds one folder (the name of the source database): it becomes the folder of the tenant
        odoo_files 'set -e; mkdir -p /var/lib/odoo/filestore; cd /var/lib/odoo/filestore; [ ! -e "$1" ]
                    mkdir ".import-$1"; tar -xzf - -C ".import-$1"
                    [ "$(ls -A ".import-$1" | wc -l)" -eq 1 ]; mv ".import-$1"/* "$1"; rmdir ".import-$1"' "$db" < "$files" \
            || die "the filestore archive could not be unpacked"
    fi
    finish_import "$code" "$mode" "$dir" "$(basename "$dump")" update
}

cmd_update() {
    local target="$1" mods="${2:-$MODULES}"
    local dbs
    if [[ "$target" == "--all" ]]; then
        dbs="$(psql_db postgres "SELECT datname FROM pg_database WHERE datname ~ '^tenant_[a-z0-9]+\$' ORDER BY 1")"
    else
        code_ok "$target"; dbs="$(db_of "$target")"
    fi
    for db in $dbs; do
        local code="${db#tenant_}"
        echo "== $db: backup"; cmd_backup "$code" >/dev/null
        echo "== $db: update"
        if odoo_run "$db" -u "$mods" --stop-after-init --no-http > "backups/tenants/$code/update-$(date +%Y%m%d-%H%M%S).log" 2>&1; then
            echo "   ok"
        else
            echo "   FAILED: see backups/tenants/$code/ (other tenants continue)"
        fi
    done
}

cmd_list() {
    for db in $(psql_db postgres "SELECT datname FROM pg_database WHERE datname ~ '^tenant_[a-z0-9]+\$' ORDER BY 1"); do
        printf '%-24s %s\n' "$db" "$(psql_db "$db" "SELECT value FROM ir_config_parameter WHERE key = 'billo_saas.state'" 2>/dev/null || echo '?')"
    done
}

case "${1:-}" in
    create) [[ $# -eq 3 ]] || die "create <code> <admin-email>"; cmd_create "$2" "$3" ;;
    block) [[ $# -ge 2 ]] || die "block <code> [reason]"; code_ok "$2"; set_state "$2" blocked "${3:-}" ;;
    unblock) [[ $# -eq 2 ]] || die "unblock <code>"; code_ok "$2"; set_state "$2" active ;;
    archive) [[ $# -eq 2 ]] || die "archive <code>"; code_ok "$2"; dir="$(cmd_backup "$2")"; set_state "$2" archived "archived, backup $dir"
             echo "backup: $dir — remove the DNS name / proxy route of $2; the database is NOT deleted" ;;
    backup) [[ $# -eq 2 ]] || die "backup <code>"; cmd_backup "$2" ;;
    restore) [[ $# -ge 3 ]] || die "restore <code> <backup-dir> --yes"; cmd_restore "$2" "$3" "${4:-}" ;;
    import-file) [[ $# -ge 3 ]] || die "import-file <code> <dump> [filestore.tgz] [--live]"; cmd_import_file "${@:2}" ;;
    import) [[ $# -ge 3 ]] || die "import <code> <source-db> [--live]"; cmd_import "$2" "$3" "${4:-}" ;;
    update) [[ $# -ge 2 ]] || die "update <code>|--all [modules]"; cmd_update "$2" "${3:-}" ;;
    list) cmd_list ;;
    *) sed -n '2,20p' "$0"; exit 1 ;;
esac
