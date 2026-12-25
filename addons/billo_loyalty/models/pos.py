import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    billo_is_bonus = fields.Boolean("Paid with bonus points", readonly=True)

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ["billo_is_bonus"]


class PosOrder(models.Model):
    _inherit = "pos.order"

    billo_loyalty_done = fields.Boolean("Bonus booked", default=False, copy=False, readonly=True)
    # The bonus cron looks for paid orders that are not booked yet: a handful
    # among all the orders ever made.
    _billo_loyalty_todo_idx = models.Index("(id) WHERE billo_loyalty_done IS NOT TRUE")
    billo_bonus_earned = fields.Integer(compute="_compute_billo_bonus")
    billo_bonus_spent = fields.Integer(compute="_compute_billo_bonus")

    def _compute_billo_bonus(self):
        Move = self.env["billo.loyalty.move"].sudo()
        for order in self:
            moves = Move.search([("pos_order_id", "=", order.id)]) if order.id else Move
            order.billo_bonus_earned = sum(moves.filtered(lambda m: m.kind == "accrual").mapped("points"))
            order.billo_bonus_spent = -sum(moves.filtered(lambda m: m.kind == "redeem").mapped("points"))

    def _process_saved_order(self, draft):
        order_id = super()._process_saved_order(draft)
        if not draft and self.state in ("paid", "done", "invoiced") and not self.billo_loyalty_done:
            # A bonus problem never blocks the sale: the scheduled job retries.
            try:
                with self.env.cr.savepoint():
                    self.env["billo.loyalty"]._book_order(self)
            except Exception:
                _logger.exception("Bonus booking postponed for order %s", self.name)
        return order_id

    def billo_bonus_of_orders(self, uuids):
        """Earned / spent points of saved sales (receipt of the cash desk)."""
        self.env["billo.loyalty"]._check_cashier()
        orders = self.sudo().search([("uuid", "in", list(uuids or [])[:50]),
                                     ("company_id", "in", self.env.user.company_ids.ids)])
        return {o.uuid: {"earned": o.billo_bonus_earned, "spent": o.billo_bonus_spent} for o in orders}


class BilloPos(models.AbstractModel):
    _inherit = "billo.pos"

    @api.model
    def _prepare_payment_methods(self, config):
        super()._prepare_payment_methods(config)
        self.env["billo.loyalty"]._ensure_bonus_methods(config)


class PosSession(models.Model):
    _inherit = "pos.session"

    @api.model_create_multi
    def create(self, vals_list):
        # Payment methods cannot change during a shift: a desk that missed the
        # bonus method (shift open at install) gets it before the next shift.
        configs = self.env["pos.config"].browse([v.get("config_id") for v in vals_list if v.get("config_id")])
        configs = configs.exists().filtered(lambda c: not c.current_session_id)
        if configs:
            self.env["billo.loyalty"]._ensure_bonus_methods(configs)
        return super().create(vals_list)
