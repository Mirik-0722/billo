{
    "name": "Billo Inventory",
    "summary": "Stock by warehouse, receipts and opening inventory for Billo",
    "description": """
* Stock per warehouse: on hand, reserved and free quantity with unit.
* Receipt documents (responsible user, date, partner, reason) created and
  validated through standard Odoo pickings: stock.quant is never changed
  directly.
* Opening balance through an inventory adjustment, allowed only for
  products without stock history in the warehouse, so one quantity is
  never entered twice.
* Idempotent: repeated or concurrent submits create one document.
* Lots and expiry dates (FEFO): lot and expiry are entered on receipt,
  the "Lots" tab shows near and expired lots.
* Transfers between branches: the same legal entity through the transit
  location; another legal entity only after the accountant approves.
  Partial receipt keeps the rest in transit; a shortage is recorded.
""",
    "version": "19.0.1.2.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_product", "stock", "product_expiry"],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_config_parameter_data.xml",
        "data/billo_stock_data.xml",
        "views/billo_inventory_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_inventory/static/src/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
