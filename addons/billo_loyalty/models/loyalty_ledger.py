from odoo import api, fields, models
from odoo.exceptions import UserError

KINDS = [
    ("accrual", "Accrued"),
    ("reserve", "Reserved"),
    ("redeem", "Spent"),
    ("release", "Released"),
    ("reversal", "Reversed (return)"),
    ("expire", "Expired"),
    ("adjustment", "Adjustment"),
]


class BilloLoyaltyAccount(models.Model):
    """Bonus account of a customer: one for the whole network.

    ``balance`` and ``hold`` are kept in step with the ledger inside the same
    transaction while the row is locked (``SELECT ... FOR UPDATE``), so two
    cash desks spending from one account are serialized.
    """

    _name = "billo.loyalty.account"
    _description = "Billo bonus account"
    _rec_name = "partner_id"

    partner_id = fields.Many2one("res.partner", required=True, ondelete="restrict", index=True)
    balance = fields.Integer("Points", default=0, readonly=True)
    hold = fields.Integer("Reserved points", default=0, readonly=True)
    move_ids = fields.One2many("billo.loyalty.move", "account_id", readonly=True)

    _partner_unique = models.UniqueIndex("(partner_id)", "A customer has one bonus account.")

    @property
    def available(self):
        return self.balance - self.hold

    @api.model
    def _for_partner(self, partner, lock=True):
        """The account of ``partner`` (created on first use), row-locked."""
        Account = self.sudo()
        account = Account.search([("partner_id", "=", partner.id)], limit=1)
        if not account:
            # Two first operations at once: the unique index lets one insert win.
            self.env.cr.execute(
                """INSERT INTO billo_loyalty_account (partner_id, balance, hold, create_uid, write_uid, create_date, write_date)
                   VALUES (%s, 0, 0, %s, %s, now() at time zone 'UTC', now() at time zone 'UTC')
                   ON CONFLICT (partner_id) DO NOTHING""",
                (partner.id, self.env.uid, self.env.uid))
            account = Account.search([("partner_id", "=", partner.id)], limit=1)
        if lock:
            self.env.cr.execute("SELECT id FROM billo_loyalty_account WHERE id = %s FOR UPDATE", (account.id,))
            account.invalidate_recordset(["balance", "hold"])
        return account

    def write(self, vals):
        if not self.env.context.get("billo_loyalty_post"):
            raise UserError(self.env._("A bonus account changes only through bonus operations."))
        return super().write(vals)

    def unlink(self):
        raise UserError(self.env._("A bonus account cannot be deleted."))


class BilloLoyaltyMove(models.Model):
    """Immutable bonus operation."""

    _name = "billo.loyalty.move"
    _description = "Billo bonus operation"
    _order = "id desc"

    account_id = fields.Many2one("billo.loyalty.account", required=True, index=True, readonly=True, ondelete="restrict")
    partner_id = fields.Many2one(related="account_id.partner_id", store=True, index=True)
    kind = fields.Selection(KINDS, required=True, readonly=True)
    points = fields.Integer("Points (balance)", readonly=True, help="Change of the balance.")
    hold = fields.Integer("Points (reserved)", readonly=True, help="Change of the reserved points.")
    amount = fields.Float("Amount (so‘m)", readonly=True, help="Points × value of a point at the time.")
    company_id = fields.Many2one("res.company", "Branch", readonly=True, index=True, ondelete="restrict")
    pos_config_id = fields.Many2one("pos.config", "Cash desk", readonly=True, ondelete="set null")
    pos_order_id = fields.Many2one("pos.order", "Order", readonly=True, index="btree_not_null", ondelete="set null")
    origin_order_id = fields.Many2one("pos.order", "Original sale", readonly=True, index="btree_not_null",
                                      ondelete="set null", help="For a return: the sale that is returned.")
    order_uuid = fields.Char(readonly=True, index="btree_not_null")
    reserve_id = fields.Many2one("billo.loyalty.move", "Reservation", readonly=True, ondelete="restrict")
    reserve_state = fields.Selection(
        [("active", "Active"), ("redeemed", "Spent"), ("released", "Released")], readonly=True)
    expire_date = fields.Date(readonly=True)
    reason = fields.Char(readonly=True)
    op_key = fields.Char("Operation key", required=True, readonly=True)
    user_id = fields.Many2one("res.users", readonly=True, default=lambda self: self.env.user, ondelete="set null")

    _op_key_unique = models.UniqueIndex("(op_key)", "This bonus operation was already booked.")
    # the cron that releases forgotten reservations reads only the active ones
    _reserve_active_idx = models.Index("(create_date) WHERE kind = 'reserve' AND reserve_state = 'active'")
    # the bonus report of a period
    _company_period_idx = models.Index("(company_id, create_date)")

    def write(self, vals):
        # Only the state of a reservation moves (active → redeemed/released).
        if set(vals) - {"reserve_state"} or not self.env.context.get("billo_loyalty_post"):
            raise UserError(self.env._("Bonus operations cannot be changed."))
        return super().write(vals)

    def unlink(self):
        raise UserError(self.env._("Bonus operations cannot be deleted."))
