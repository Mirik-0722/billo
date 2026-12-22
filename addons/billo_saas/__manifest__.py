{
    "name": "Billo SaaS tenant",
    "summary": "State of the customer database (active / blocked / archived) and sign-in guard",
    "description": """
Billo SaaS (B13)
================
Installed in every customer database. The platform operator changes the
state of the tenant with ``scripts/saas/tenant.sh`` (block, unblock,
archive); nobody inside the database can change it from the interface.

* A blocked or archived tenant cannot sign in, and open sessions end at
  the next request.
* Nothing here deletes a database: deletion is never tied to the
  subscription.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["base", "web"],
    "data": ["data/saas_data.xml"],
    "installable": True,
    "license": "LGPL-3",
}
