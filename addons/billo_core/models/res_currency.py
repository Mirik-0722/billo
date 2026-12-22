from odoo import api, models

# Odoo's currency data ships "лв" (the Bulgarian lev sign) as the symbol of
# the Uzbek som. Billo shows "so‘m", as Uzbek shops and receipts do.
UZS_ODOO_SYMBOL = "лв"
UZS_BILLO_SYMBOL = "so‘m"


class ResCurrency(models.Model):
    _inherit = "res.currency"

    @api.model
    def _billo_fix_uzs_symbol(self):
        """Replace Odoo's wrong UZS symbol. A symbol changed by hand is kept."""
        uzs = self.env.ref("base.UZS", raise_if_not_found=False)
        if uzs and uzs.symbol == UZS_ODOO_SYMBOL:
            uzs.symbol = UZS_BILLO_SYMBOL
