from odoo import api, fields, models


class PosConfig(models.Model):
    _inherit = "pos.config"

    billo_cashier_max_discount = fields.Float(
        "Maximum discount of a cashier (%)", default=10.0,
        help="Line discount a cashier may give on this cash desk; branch managers are not limited.")

    # Billo serves shops and fast-food places with the same cash desk: the
    # kind decides the wording and what the cashier is asked.
    billo_mode = fields.Selection(
        [("retail", "Shop"), ("food", "Fast food, café")], string="Kind of cash desk",
        default="retail", required=True,
        help="Fast food: dishes instead of barcodes, “here / take away” on every "
             "order and the order number on the receipt.")

    @api.model
    def _load_pos_data_fields(self, config):
        fields_list = super()._load_pos_data_fields(config)
        return fields_list + ["billo_cashier_max_discount", "billo_mode"] if fields_list else fields_list


class ResUsers(models.Model):
    _inherit = "res.users"

    billo_discount_unlimited = fields.Boolean(compute="_compute_billo_discount_unlimited")

    def _compute_billo_discount_unlimited(self):
        for user in self:
            user.billo_discount_unlimited = user.has_group("billo_core.group_billo_branch_manager")

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ["billo_discount_unlimited"]

    def _has_cash_move_permission(self):
        """Cash in / out on the cash screen (collection, small expenses).

        Odoo allows it to its own POS managers and accountants only; Billo
        staff has neither right, so nobody at the cash desk could record that
        cash left the drawer. Every movement keeps the cashier and the reason
        and waits on the accounting page until the head says what it was.
        """
        self.ensure_one()
        return super()._has_cash_move_permission() or self.has_group("billo_core.group_billo_cashier")


class PosOrder(models.Model):
    _inherit = "pos.order"

    # Fast food: where the order is eaten (printed on the receipt and on the
    # kitchen slip). Empty on shop cash desks.
    billo_order_type = fields.Selection(
        [("here", "Here"), ("takeaway", "Take away")], string="Order type", copy=False)
