from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    billo_mxik_code = fields.Char(
        string="MXIK (IKPU) code",
        index="btree_not_null",
        copy=False,
        help="Product classification code for fiscal receipts. Must be checked "
             "per product against the official classifier; do not reuse one "
             "code for all diapers or porridge.",
    )
    billo_package_code = fields.Char(
        string="Package code",
        copy=False,
        help="Package (unit of packaging) code required by the fiscal provider.",
    )
