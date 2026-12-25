{
    "name": "Billo Kitchen Screens",
    "summary": "Fast food: kitchen screen for the cooks and the order board for the customers",
    "description": """
Billo kitchen screens (B07, fast food)
======================================
* A paid order of a “fast food” cash desk goes to the kitchen with its order
  number: new → cooking → ready → handed over.
* Kitchen screen (a tablet in the kitchen): the tickets with the dishes, the
  “here / take away” mark and the waiting time; the cook moves a ticket
  with one tap.
* Order board (a TV for the customers): the numbers that are being cooked
  and the numbers that are ready.
* The fast-food cash screen has an "Orders" button: the cashier sees the
  orders of the kitchen, marks them as ready and hands them over.
* Both screens open by a secret link of the branch, without a sign-in. The
  head of the network or the branch manager gets the links on the “Cash
  desks” page and can replace them. The screens show no customer data and
  no money.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_pos"],
    "data": [
        "views/kitchen_templates.xml",
    ],
    "assets": {
        "web.assets_backend": ["billo_kitchen/static/src/backend/**/*"],
        # the "Orders" button and list of the fast-food cash screen
        "point_of_sale._assets_pos": ["billo_kitchen/static/src/epos/**/*"],
    },
    "installable": True,
    "license": "LGPL-3",
}
