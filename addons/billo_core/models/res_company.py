from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    billo_code = fields.Char(
        string="Billo internal company code",
        index=True,
        copy=False,
        help="Optional internal identifier for Billo integrations; not a tax ID.",
    )
