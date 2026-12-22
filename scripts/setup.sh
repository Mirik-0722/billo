#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v openssl >/dev/null || { echo "openssl kerak"; exit 1; }
command -v docker >/dev/null || { echo "Docker Desktop kerak"; exit 1; }
docker compose version >/dev/null
if [[ ! -f .env ]]; then
  (umask 077
    printf 'POSTGRES_PASSWORD=%s\nODOO_DB_PASSWORD=%s\nODOO_PORT=8069\n' \
        "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > .env
  )
fi
if [[ ! -f config/odoo.conf ]]; then
  secret="$(openssl rand -hex 24)"
  sed "s/__MASTER_PASSWORD__/${secret}/" config/odoo.conf.example > config/odoo.conf
  chmod 644 config/odoo.conf
  (umask 077; printf '%s\n' "$secret" > config/.master-password)
fi
echo "Local konfiguratsiya tayyor. Mavjud .env va odoo.conf almashtirilmadi."
echo "Keyingi buyruq: docker compose up -d"
echo "Master password: cat config/.master-password (yoki odoo.conf)"
