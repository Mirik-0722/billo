from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    billo_pos_config_id = fields.Many2one(
        "pos.config", string="Billo cash desk", copy=False,
        help="Cash desk the cashier works at (shown in the Billo staff list).",
    )
    billo_must_change_password = fields.Boolean(
        string="Must change the password", copy=False, groups="base.group_system",
        help="Set when a manager gives an initial password: Billo asks for a new one at the next sign-in.",
    )
