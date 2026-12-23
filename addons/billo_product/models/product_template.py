from odoo import api, fields, models

# A change of one of these is shown on open cash desks and lists at once.
LIVE_FIELDS = {
    "name", "list_price", "active", "sale_ok", "available_in_pos", "categ_id", "pos_categ_ids",
    "uom_id", "taxes_id", "is_storable", "type", "tracking", "barcode", "default_code", "image_1920",
    "billo_mxik_code", "billo_package_code",
}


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

    @api.model_create_multi
    def create(self, vals_list):
        templates = super().create(vals_list)
        self.env["billo.live"]._billo_products_changed(templates)
        return templates

    def write(self, vals):
        res = super().write(vals)
        if LIVE_FIELDS.intersection(vals):
            self.env["billo.live"]._billo_products_changed(self)
        return res
