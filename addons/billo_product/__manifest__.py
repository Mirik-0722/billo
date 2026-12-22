{
    "name": "Billo Products",
    "summary": "Product list, barcode search and quick product form for Billo",
    "description": """
* Product list with barcode scanner / name search, category filter,
  archive and pagination (50 per page).
* Quick product form: name, barcode, sale price, category, unit, cost
  (only for allowed roles), MXIK (IKPU) and package codes.
* Barcodes are stored as text (leading zeros kept) and are unique per
  variant in the whole database, enforced by a unique index; repeated or
  parallel submits never create a second product.
* Variant attributes for diapers (size, pack count) and porridge
  (weight, kind).
""",
    "version": "19.0.1.2.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_web", "billo_branch", "product", "stock", "barcodes", "base_import"],
    "data": [
        "security/billo_product_security.xml",
        "data/product_attribute_data.xml",
        "data/billo_uom_data.xml",
        "views/product_template_views.xml",
        "views/billo_product_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_product/static/src/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
