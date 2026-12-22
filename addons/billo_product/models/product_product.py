from odoo import models


class ProductProduct(models.Model):
    _inherit = "product.product"

    # Odoo only checks barcode uniqueness in Python (race-prone) and per
    # company. Billo uses one shared catalog per client database: one barcode
    # identifies exactly one variant, archived variants included.
    _billo_barcode_unique = models.UniqueIndex(
        "(barcode) WHERE barcode IS NOT NULL AND barcode <> ''",
        "This barcode is already assigned to another product.",
    )
