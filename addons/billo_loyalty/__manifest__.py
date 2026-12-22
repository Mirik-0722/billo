{
    "name": "Billo Loyalty",
    "summary": "One bonus account per customer for the whole network, immutable ledger",
    "description": """
Billo Bonus (B08)
=================
Odoo ``loyalty`` / ``pos_loyalty`` were checked first: their programs and
cards belong to one company, points are spent without a reservation (two
cash desks can spend the same points) and they are spent offline too. The
network needs one balance for all branches (5 companies / STIRs), so Billo
keeps its own ledger:

* One bonus account per customer (customers are shared by the network,
  B06). Bonuses never leave this database (no transfer between SaaS
  databases).
* Rules: accrual %, value of 1 point, minimal check, maximal share paid by
  points, expiry, excluded products and categories, rounding.
* Immutable ledger: accrual, reserve, redeem, release, reversal, expire,
  adjustment. Every operation keeps the source branch, cash desk, order,
  reason, time and a unique operation key (repeats are ignored).
* Spending is serialized per account (row lock): reserve at the cash desk,
  redeem when the sale is saved, release when cancelled; expired
  reservations are released by a scheduled job.
* Returns reverse the accrued points and give back the spent points in
  proportion to the returned amount. A balance can become negative when the
  customer already spent the points of a returned sale (rule to confirm
  with the accountant).
* Spending is blocked offline; accruals of offline sales are booked once
  when the sale reaches the server.
* Cash desk: bonus balance of the customer and “Pay with bonus” (a
  payment method of its own, so returns give the points back).
* “Loyalty program” page: rules, KPIs, operations, branch report (earned
  and spent per branch) and a customer ledger with manual adjustments.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_pos", "billo_crm"],
    "data": [
        "security/ir.model.access.csv",
        "data/loyalty_data.xml",
        "views/billo_loyalty_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_loyalty/static/src/pages/**/*",
        ],
        "point_of_sale._assets_pos": [
            "billo_loyalty/static/src/epos/**/*",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "license": "LGPL-3",
}
