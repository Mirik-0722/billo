# Billo: Odoo with the Billo modules inside the image (Coolify / CI build this file).
# The image holds code only. Databases, files, secrets and backups live in volumes;
# passwords come from the environment at run time.
#
# The Odoo build is pinned: it is the one the modules were tested with. To move to a newer
# build, change the digest, run the tests (CI does) and deploy.
ARG ODOO_IMAGE=odoo:19.0@sha256:0b0bac1f55c6d36fbad228601eba490ba7ac819d8e08eb8c25221675ebc10de7
FROM ${ODOO_IMAGE}

USER root
# pg_dump / pg_restore of the same major version as the PostgreSQL server (16): a dump
# written by a newer client does not restore cleanly into an older server.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-16 \
    && rm -rf /var/lib/apt/lists/*
ENV LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    PATH=/usr/lib/postgresql/16/bin:$PATH \
    BILLO_RUNTIME=container \
    BILLO_COMPOSE_DIR=/var/lib/billo \
    BILLO_ADDONS_DIR=/mnt/extra-addons

COPY --chown=odoo:odoo addons /mnt/extra-addons
COPY --chown=odoo:odoo scripts/saas /opt/billo/scripts/saas
COPY --chown=odoo:odoo deploy/coolify/bin /opt/billo/bin
# One checksum per module: after a deploy only the modules that changed are updated.
RUN chmod 755 /opt/billo/bin/* /opt/billo/scripts/saas/*.sh /opt/billo/scripts/saas/worker.py \
    && cd /mnt/extra-addons \
    && for m in */; do m="${m%/}"; [ -f "$m/__manifest__.py" ] || continue; \
         printf '%s %s\n' "$m" "$(find "$m" -type f ! -name '*.pyc' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)"; \
       done > /opt/billo/modules.sha256 \
    # volumes mounted here start with these folders and this owner
    && install -d -o odoo -g odoo -m 700 /var/lib/billo /var/lib/billo/secrets /var/lib/billo/backups /var/lib/billo/state \
    && chown odoo:odoo /etc/odoo /etc/odoo/odoo.conf

USER odoo
EXPOSE 8069 8072
ENTRYPOINT ["/opt/billo/bin/entrypoint.sh"]
CMD ["odoo"]
