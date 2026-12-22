{
    "name": "Billo CRM",
    "summary": "Customers shared by all branches, found by phone at the cash desk",
    "description": """
Billo customers (B06)
=====================
* One customer profile per phone number for the whole network: the phone
  is normalised (93 123 45 67 and +998931234567 are the same number,
  other countries keep their own code) and a partial unique index stops
  two cash desks from creating the same customer at the same time. Other
  contacts (suppliers, companies) are not constrained.
* Cash desk API: quick search by phone and registration with the full
  name. A sale can always be finished without a customer.
* Cashiers see only a short name and a masked phone; purchase history is
  limited to the branches of the user; changing a phone and merging
  duplicates need a manager.
* "Customers" page in Billo (design screen "Mijozlar").
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_web", "billo_branch", "point_of_sale"],
    "data": [
        "views/billo_crm_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_crm/static/src/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
