from odoo import api, fields, models

PAPER_WIDTHS = [("58", "58 mm"), ("80", "80 mm")]


class ResCompany(models.Model):
    """Receipt settings of a branch (page "Receipt design")."""

    _inherit = "res.company"

    billo_receipt_shop = fields.Char("Shop name on the receipt")
    billo_receipt_branch_line = fields.Char("Branch and address on the receipt")
    # Empty = "Thank you for your purchase!" in the language of the cash desk.
    billo_receipt_footer = fields.Char("Receipt footer")
    billo_receipt_width = fields.Selection(PAPER_WIDTHS, "Paper width", default="80", required=True)
    billo_receipt_show_bonus = fields.Boolean("Show the bonus on the receipt", default=True)

    @api.model
    def _load_pos_data_fields(self, config):
        fields_list = super()._load_pos_data_fields(config)
        return fields_list + [
            "billo_receipt_shop", "billo_receipt_branch_line", "billo_receipt_footer",
            "billo_receipt_width", "billo_receipt_show_bonus",
        ]
