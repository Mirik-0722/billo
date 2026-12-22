{
    "name": "Billo ERP Core",
    "summary": "Billo roles, company scope checks and shared server helpers",
    "description": """
Billo ERP core
==============
* Billo roles (network head, branch manager, cashier, storekeeper,
  accountant, administrator) as Odoo groups.
* ``billo.workspace``: bootstrap data for the Billo UI and server-side
  validation of company identifiers received from the client.
* Optional internal company code (not a tax ID).
* Uzbek som symbol "so‘m" instead of Odoo's "лв".
""",
    "version": "19.0.1.2.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["base", "web"],
    "data": [
        "security/billo_security.xml",
        "security/ir.model.access.csv",
        "views/res_company_views.xml",
        "data/res_currency_data.xml",
    ],
    "application": False,
    "installable": True,
    "license": "LGPL-3",
}
