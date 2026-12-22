{
    "name": "Billo POS",
    "summary": "Cash desks of the branches, managed inside Billo",
    "description": """
Billo cash desks (B07, step 1)
==============================
* "Cash desks" page in Billo: a branch manager adds the cash desks of his
  branches (name, branch, warehouse); cash and card payment methods and
  the accounting journals are prepared automatically.
* Cashiers get the Point of Sale user right; the cash desk of a cashier
  is chosen in the employee form.
* "Connect this computer": the computer becomes that cash desk (device
  registered for PIN sign-in); after a PIN sign-in there the cashier goes
  straight to this cash desk. A new cash desk offers it right away.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_brand", "billo_staff", "billo_inventory", "billo_crm", "point_of_sale"],
    "data": [
        "security/billo_pos_security.xml",
        "views/billo_pos_menus.xml",
        "views/pin_templates.xml",
        "data/billo_pos_data.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_pos/static/src/pages/**/*",
            "billo_pos/static/src/header/**/*",
        ],
        # Billo ePOS: the cash screen in the Billo design (B07).
        "point_of_sale._assets_pos": [
            "billo_pos/static/src/epos/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
