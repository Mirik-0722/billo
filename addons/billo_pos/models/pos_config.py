from odoo import api, fields, models


class PosConfig(models.Model):
    _inherit = "pos.config"

    billo_cashier_max_discount = fields.Float(
        "Maximum discount of a cashier (%)", default=10.0,
        help="Line discount a cashier may give on this cash desk; branch managers are not limited.")

    @api.model
    def _load_pos_data_fields(self, config):
        fields_list = super()._load_pos_data_fields(config)
        return fields_list + ["billo_cashier_max_discount"] if fields_list else fields_list


class ResUsers(models.Model):
    _inherit = "res.users"

    billo_discount_unlimited = fields.Boolean(compute="_compute_billo_discount_unlimited")

    def _compute_billo_discount_unlimited(self):
        for user in self:
            user.billo_discount_unlimited = user.has_group("billo_core.group_billo_branch_manager")

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ["billo_discount_unlimited"]
