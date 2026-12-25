#!/usr/bin/env bash
# Billo SaaS on a server: Ubuntu with Docker and nginx. Other sites may live on the same server.
#
#   scripts/saas/server.sh check                       read-only: what the server has, what is missing
#   scripts/saas/server.sh app <operator-email>        .env, odoo.conf, containers, the panel database
#   scripts/saas/server.sh nginx <cert.pem> <key.pem>  site for admin.<domain> and *.<domain>: nginx -t, reload
#   scripts/saas/server.sh services                    systemd: the worker and the nightly backup
#   scripts/saas/server.sh status
#
# Run it from the checkout, as a user that may use docker. "nginx" and "services" call sudo.
# No file of another site is changed, nothing becomes a default_server, and the nginx site is
# switched on only if "nginx -t" passes (otherwise the previous state is put back).
#
# Environment: BILLO_DOMAIN       default billo.uz
#              ODOO_PORT          default 8069 (loopback only)
#              ODOO_GEVENT_PORT   default 8072 (websocket, loopback only)
#              BILLO_WORKERS      Odoo worker processes, default 4
set -euo pipefail
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPTS/../.." && pwd)"
cd "$ROOT"

DOMAIN="${BILLO_DOMAIN:-billo.uz}"
# The Odoo build everything was tested with (a multi-platform digest of odoo:19.0).
TESTED_IMAGE="odoo@sha256:0b0bac1f55c6d36fbad228601eba490ba7ac819d8e08eb8c25221675ebc10de7"
SITE=/etc/nginx/sites-available/billo-saas.conf
LINK=/etc/nginx/sites-enabled/billo-saas.conf
SNIPPETS=/etc/nginx/snippets

die() { echo "error: $*" >&2; exit 1; }
ok() { printf '  ok       %s\n' "$*"; }
note() { printf '  NOTE     %s\n' "$*"; }
missing() { printf '  MISSING  %s\n' "$*"; PROBLEMS=$((PROBLEMS + 1)); }
env_value() { [[ -f .env ]] && grep -E "^$1=" .env | tail -1 | cut -d= -f2- || true; }
port_of() { local v; v="$(env_value "$1")"; echo "${v:-${!1:-$2}}"; }
port_busy() { ss -ltnH 2>/dev/null | awk '{print $4}' | grep -qE "[:.]$1\$"; }

cmd_check() {
    PROBLEMS=0
    echo "== server"
    note "$(. /etc/os-release 2>/dev/null && echo "${PRETTY_NAME:-unknown OS}"), $(nproc 2>/dev/null || echo '?') CPU"
    local ram; ram="$(awk '/MemTotal/ {printf "%d", $2 / 1024}' /proc/meminfo 2>/dev/null || echo 0)"
    local free; free="$(awk '/MemAvailable/ {printf "%d", $2 / 1024}' /proc/meminfo 2>/dev/null || echo 0)"
    if (( ram >= 3600 )); then ok "RAM ${ram} MB (free now: ${free} MB)"; else missing "RAM ${ram} MB: Billo needs about 4 GB with a few firms"; fi
    local disk; disk="$(df -Pm . | awk 'NR == 2 {print $4}')"
    if (( disk >= 20000 )); then ok "disk: ${disk} MB free here"; else note "disk: ${disk} MB free here (databases, files and backups grow)"; fi

    echo "== programs"
    local tool
    for tool in docker git openssl python3 curl ss; do
        if command -v "$tool" >/dev/null; then ok "$tool"; else missing "$tool"; fi
    done
    if docker compose version >/dev/null 2>&1; then ok "docker compose"; else missing "docker compose plugin"; fi
    if docker ps >/dev/null 2>&1; then ok "this user may use docker"; else missing "this user may not use docker (group docker)"; fi
    if command -v nginx >/dev/null; then ok "$(nginx -v 2>&1)"; else missing "nginx"; fi

    echo "== ports (loopback) Billo would use"
    local name port
    for name in ODOO_PORT:8069 ODOO_GEVENT_PORT:8072; do
        port="$(port_of "${name%%:*}" "${name##*:}")"
        if port_busy "$port"; then
            if docker compose ps --status running 2>/dev/null | grep -q odoo; then ok "$port: Billo itself"
            else missing "$port is in use: choose another one (${name%%:*}=… before \"app\")"; fi
        else ok "$port is free"; fi
    done

    echo "== nginx sites of this server (nothing of this is changed)"
    if [[ -d /etc/nginx ]]; then
        grep -rhoE "^\s*server_name\s+[^;]+" /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null \
            | sed -E 's/^\s*server_name\s+//' | tr ' ' '\n' | grep -v '^$' | sort -u | sed 's/^/           /' || true
        if grep -rqE "listen[^;]*default_server" /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null; then
            note "a default_server exists: Billo adds none"
        fi
        if grep -rhoE "^\s*server_name\s+[^;]+" /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null | grep -qF "*.$DOMAIN"; then
            [[ -e "$LINK" ]] || missing "another site already answers *.$DOMAIN: it would hide the firms"
        fi
        grep -rhoE "^\s*ssl_certificate\s+[^;]+" /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null \
            | awk '{print $2}' | sort -u | sed 's/^/           certificate: /' || true
        [[ -d /etc/nginx/sites-enabled ]] || missing "/etc/nginx/sites-enabled (this script installs the site there)"
    fi

    echo "== other containers on this server"
    docker ps --format '           {{.Names}}  {{.Ports}}' 2>/dev/null | grep -v 'billo-erp-' || true

    echo "== DNS"
    local host
    for host in "admin.$DOMAIN" "dns-check-$RANDOM.$DOMAIN"; do
        if getent hosts "$host" >/dev/null 2>&1; then ok "$host resolves"; else missing "$host does not resolve: add the A records admin and * for $DOMAIN"; fi
    done

    echo
    if (( PROBLEMS )); then echo "$PROBLEMS thing(s) to settle before the install."; else echo "The server is ready for: scripts/saas/server.sh app <operator-email>"; fi
}

cmd_app() {
    local email="$1"
    [[ "$email" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || die "operator e-mail"
    command -v openssl >/dev/null || die "openssl is missing"
    docker compose version >/dev/null 2>&1 || die "docker compose is missing"
    local port gevent
    port="$(port_of ODOO_PORT 8069)"; gevent="$(port_of ODOO_GEVENT_PORT 8072)"
    if [[ ! -f .env ]]; then
        port_busy "$port" && die "port $port is in use: run with ODOO_PORT=<free port>"
        port_busy "$gevent" && die "port $gevent is in use: run with ODOO_GEVENT_PORT=<free port>"
        (umask 077; printf 'POSTGRES_PASSWORD=%s\nODOO_DB_PASSWORD=%s\nODOO_PORT=%s\nODOO_GEVENT_PORT=%s\nODOO_IMAGE=%s\nBILLO_DOMAIN=%s\n' \
            "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" "$port" "$gevent" "$TESTED_IMAGE" "$DOMAIN" > .env)
        echo ".env written (mode 600)"
    fi
    if [[ ! -f config/odoo.conf ]]; then
        # list_db = False: the master password opens nothing, it only must not be a known value
        sed -e "s/__MASTER_PASSWORD__/$(openssl rand -hex 24)/" -e "s/^workers = .*/workers = ${BILLO_WORKERS:-4}/" \
            config/odoo.saas.conf.example > config/odoo.conf
        chmod 644 config/odoo.conf
        echo "config/odoo.conf written"
    fi
    grep -qE '^dbfilter *= *\^\(tenant\|platform\)_%d\$' config/odoo.conf || die "config/odoo.conf is not the SaaS configuration (dbfilter)"
    [[ -f docker-compose.override.yml ]] || cp deploy/saas/docker-compose.override.yml docker-compose.override.yml
    docker compose up -d
    local i
    for i in $(seq 1 60); do
        docker compose exec -T postgres pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && break
        sleep 2
    done
    if [[ ! -f secrets/platform.env ]]; then
        BILLO_URL_TEMPLATE="https://%s.$DOMAIN" BILLO_PLATFORM_CONNECT="127.0.0.1:$port" "$SCRIPTS/platform.sh" init "$email"
        docker compose restart odoo >/dev/null
    fi
    local code=000
    for i in $(seq 1 60); do
        code="$(curl -s -o /dev/null -m 10 -w '%{http_code}' -H "Host: admin.$DOMAIN" "http://127.0.0.1:$port/web/login" || true)"
        [[ "$code" == 200 ]] && break
        sleep 3
    done
    [[ "$code" == 200 ]] || die "the panel does not answer on 127.0.0.1:$port (docker compose logs odoo)"
    echo "Billo runs on 127.0.0.1:$port. Operator sign-in: secrets/platform.env"
    echo "next: scripts/saas/server.sh nginx <cert.pem> <key.pem>, then: scripts/saas/server.sh services"
}

render() {  # render <template> <cert> <key>: the template with this server's values, on stdout
    sed -e "s|__DOMAIN_RE__|${DOMAIN//./\\\\.}|g" -e "s|__DOMAIN__|$DOMAIN|g" \
        -e "s|__ODOO_PORT__|$(port_of ODOO_PORT 8069)|g" -e "s|__GEVENT_PORT__|$(port_of ODOO_GEVENT_PORT 8072)|g" \
        -e "s|__CERT__|${2:-}|g" -e "s|__KEY__|${3:-}|g" \
        -e "s|__DIR__|$ROOT|g" -e "s|__USER__|$(id -un)|g" "$1"
}

cmd_nginx() {
    local cert="$1" key="$2"
    command -v nginx >/dev/null || die "nginx is missing"
    [[ -d /etc/nginx/sites-enabled ]] || die "no /etc/nginx/sites-enabled"
    sudo test -r "$cert" || die "no certificate file $cert"
    sudo test -r "$key" || die "no key file $key"
    sudo openssl x509 -in "$cert" -noout -ext subjectAltName 2>/dev/null | grep -qF "*.$DOMAIN" \
        || die "the certificate does not cover *.$DOMAIN"
    local stamp tmp; stamp="$(date +%Y%m%d-%H%M%S)"; tmp="$(mktemp -d)"
    render deploy/saas/nginx/billo-saas.conf "$cert" "$key" > "$tmp/site"
    render deploy/saas/nginx/billo-proxy.conf > "$tmp/proxy"
    sudo mkdir -p "$SNIPPETS"
    local had_site=0 had_link=0
    sudo test -f "$SITE" && { had_site=1; sudo cp -p "$SITE" "$SITE.bak-$stamp"; }
    sudo test -e "$LINK" && had_link=1
    sudo install -m 644 "$tmp/proxy" "$SNIPPETS/billo-proxy.conf"
    sudo install -m 644 deploy/saas/nginx/billo-cloudflare.conf "$SNIPPETS/billo-cloudflare.conf"
    # the operator's own list of addresses is never overwritten
    sudo test -f "$SNIPPETS/billo-admin-allow.conf" || sudo install -m 644 deploy/saas/nginx/billo-admin-allow.conf "$SNIPPETS/billo-admin-allow.conf"
    sudo install -m 644 "$tmp/site" "$SITE"
    sudo ln -sfn "$SITE" "$LINK"
    if ! sudo nginx -t; then
        # put back what was there: the other sites keep running on the configuration nginx already has
        if (( had_site )); then sudo cp -p "$SITE.bak-$stamp" "$SITE"; else sudo unlink "$SITE"; fi
        (( had_link )) || sudo unlink "$LINK"
        die "nginx -t failed: the Billo site was not switched on, nginx was not reloaded"
    fi
    sudo systemctl reload nginx
    echo "nginx reloaded: https://admin.$DOMAIN and https://<code>.$DOMAIN"
    echo "to open the panel only to your addresses: edit $SNIPPETS/billo-admin-allow.conf, then: sudo nginx -t && sudo systemctl reload nginx"
}

cmd_services() {
    command -v systemctl >/dev/null || die "systemd is missing"
    [[ -f secrets/platform-worker.env ]] || die "run \"app\" first"
    local unit tmp; tmp="$(mktemp -d)"
    for unit in billo-worker.service billo-backup.service billo-backup.timer; do
        render "deploy/saas/systemd/$unit" > "$tmp/$unit"
        sudo install -m 644 "$tmp/$unit" "/etc/systemd/system/$unit"
    done
    sudo systemctl daemon-reload
    sudo systemctl enable --now billo-worker.service billo-backup.timer
    sleep 3
    systemctl is-active billo-worker.service billo-backup.timer
    echo "worker: journalctl -u billo-worker -f   backups: every night into backups/ (scripts/saas/backup-all.sh)"
}

cmd_status() {
    local port; port="$(port_of ODOO_PORT 8069)"
    docker compose ps --format '{{.Service}}: {{.Status}}'
    printf 'panel (direct): %s\n' "$(curl -s -o /dev/null -m 10 -w '%{http_code}' -H "Host: admin.$DOMAIN" "http://127.0.0.1:$port/web/login" || true)"
    printf 'panel (public): %s\n' "$(curl -s -o /dev/null -m 15 -w '%{http_code}' "https://admin.$DOMAIN/web/login" || true)"
    if command -v systemctl >/dev/null; then
        printf 'worker: %s\n' "$(systemctl is-active billo-worker.service 2>/dev/null || true)"
        printf 'backup timer: %s\n' "$(systemctl is-active billo-backup.timer 2>/dev/null || true)"
    fi
    "$SCRIPTS/tenant.sh" list
    printf 'last backup: %s\n' "$(ls -d backups/tenants/*/20* 2>/dev/null | sed 's|.*/||' | sort | tail -1)"
    df -Ph . | awk 'NR == 2 {print "disk free: " $4}'
}

case "${1:-}" in
    check) cmd_check ;;
    app) [[ $# -eq 2 ]] || die "app <operator-email>"; cmd_app "$2" ;;
    nginx) [[ $# -eq 3 ]] || die "nginx <cert.pem> <key.pem>"; cmd_nginx "$2" "$3" ;;
    services) cmd_services ;;
    status) cmd_status ;;
    *) sed -n '2,18p' "$0"; exit 1 ;;
esac
