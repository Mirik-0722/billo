{
    "name": "Billo Platform",
    "summary": "Control panel of the Billo SaaS: customers (firms), subdomains, subscriptions",
    "description": """
Billo platform panel (B13, operator side)
=========================================
Installed only in the platform database (``platform_admin``, opened at
``admin.<domain>``), never in a customer database.

* Firms: every customer has a code that is both its subdomain
  (``<code>.<domain>``) and its database (``tenant_<code>``).
* Actions: create, block, unblock, archive, back up, update. The panel
  only queues them; a worker on the server (``scripts/saas/worker.py``)
  runs ``scripts/saas/tenant.sh``, so the web server never gets rights
  to create or copy databases.
* Subscription: plan, monthly fee, paid-until date. Blocking is the
  operator's decision; nothing here deletes a database.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_web", "billo_brand"],
    "data": [
        "security/billo_platform_security.xml",
        "security/ir.model.access.csv",
        "views/billo_platform_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_platform/static/src/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
