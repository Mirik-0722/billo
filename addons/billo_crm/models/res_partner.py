from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    billo_customer = fields.Boolean("Billo customer", copy=False, index=True)
    billo_phone = fields.Char(
        "Billo customer phone", copy=False,
        help="Normalised phone (E.164) of a Billo customer: one profile per number.",
    )

    # Only Billo customers are unique by phone; other contacts are free.
    _billo_phone_uniq = models.UniqueIndex("(billo_phone) WHERE billo_phone IS NOT NULL")
