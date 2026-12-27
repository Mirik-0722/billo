#!/bin/bash
# Billo image entrypoint: writes odoo.conf from the environment, then hands over to the
# entrypoint of the Odoo image (which waits for PostgreSQL and starts Odoo) or runs the
# given command (worker, backup).
#
# The database password is NOT written to the file: Odoo's entrypoint passes it from
# $PASSWORD, and the SaaS scripts add it to a private copy (mode 600) when they need it.
set -euo pipefail

: "${HOST:=postgres}" "${PORT:=5432}" "${USER:=odoo}"
export HOST PORT USER
[[ -n "${BILLO_MASTER_PASSWORD:-}" ]] || { echo "error: BILLO_MASTER_PASSWORD is not set" >&2; exit 1; }

CONF_FILE="${ODOO_RC:-/etc/odoo/odoo.conf}"
umask 077
# the file of the image is world-readable and this one holds the master password
chmod 600 "$CONF_FILE" 2>/dev/null || true
cat > "$CONF_FILE" <<CONF
[options]
; written by /opt/billo/bin/entrypoint.sh at every start: change the environment, not this file
addons_path = /mnt/extra-addons
data_dir = /var/lib/odoo
db_host = ${HOST}
db_port = ${PORT}
db_user = ${USER}
; host -> database: <code>.<domain> opens tenant_<code>, admin.<domain> the panel (platform_admin)
dbfilter = ^(tenant|platform)_%d\$
list_db = False
admin_passwd = ${BILLO_MASTER_PASSWORD}
proxy_mode = True
workers = ${ODOO_WORKERS:-4}
db_maxconn = ${ODOO_DB_MAXCONN:-32}
max_cron_threads = ${ODOO_CRON_THREADS:-1}
limit_time_real = ${ODOO_LIMIT_TIME_REAL:-300}
limit_memory_soft = ${ODOO_LIMIT_MEMORY_SOFT:-2147483648}
limit_memory_hard = ${ODOO_LIMIT_MEMORY_HARD:-2684354560}
log_level = ${ODOO_LOG_LEVEL:-info}
CONF

case "${1:-odoo}" in
    odoo | -*) exec /entrypoint.sh "$@" ;;
    *) exec "$@" ;;
esac
