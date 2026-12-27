# PostgreSQL for Billo: the stock image plus the script that creates the role Odoo works
# with (it may create databases, it is not a superuser). The script runs once, when the
# data volume is empty.
FROM postgres:16
COPY postgres/init/01-create-odoo-role.sh /docker-entrypoint-initdb.d/01-create-odoo-role.sh
RUN chmod 755 /docker-entrypoint-initdb.d/01-create-odoo-role.sh
