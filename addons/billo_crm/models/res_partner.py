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
    # "ilike" on the name and "like" on the digits of the phone (the cash desk
    # looks a customer up on every sale). Needs pg_trgm: skipped without it.
    _billo_name_trgm = models.Index(
        lambda registry: "USING gin (name gin_trgm_ops) WHERE billo_customer IS TRUE" if registry.has_trigram else "")
    _billo_phone_trgm = models.Index(
        lambda registry: "USING gin (billo_phone gin_trgm_ops) WHERE billo_phone IS NOT NULL" if registry.has_trigram else "")
