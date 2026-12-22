#!/bin/sh
set -eu
psql --username "$POSTGRES_USER" --dbname postgres \
  -v ON_ERROR_STOP=1 -v odoo_password="$ODOO_DB_PASSWORD" <<'SQL'
CREATE ROLE odoo LOGIN CREATEDB NOSUPERUSER NOCREATEROLE
  PASSWORD :'odoo_password';
SQL
