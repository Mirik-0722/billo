import logging
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from odoo.addons.billo_crm.models.phone import normalize_phone

_logger = logging.getLogger(__name__)

PAID_STATES = ("paid", "done", "invoiced")


class BilloLoyalty(models.AbstractModel):
    """Billo Bonus: ledger operations and the API of the page and the cash desk."""

    _name = "billo.loyalty"
    _description = "Billo bonus API"

    # ------------------------------------------------------------ access
    @api.model
    def _check_group(self, xmlid, message):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group(xmlid):
            raise AccessError(message)

    @api.model
    def _check_cashier(self):
        self._check_group("billo_core.group_billo_cashier", self.env._("You are not allowed to use bonuses."))

    @api.model
    def _check_viewer(self):
        self.env["billo.workspace"]._billo_check_user()
        user = self.env.user
        if not (user.has_group("billo_core.group_billo_branch_manager") or user.has_group("billo_core.group_billo_accountant")):
            raise AccessError(self.env._("You are not allowed to see the loyalty program."))

    @api.model
    def _check_head(self):
        self._check_group("billo_core.group_billo_network_head",
                          self.env._("Only the head of the network changes bonus rules and balances."))

    @api.model
    def _rule(self):
        return self.env["billo.loyalty.rule"]._get()

    @api.model
    def _config(self, config_id):
        config = self.env["pos.config"].sudo().browse(int(config_id or 0)).exists()
        if not config or config.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("This cash desk is not available."))
        return config

    @api.model
    def _partner(self, partner_id):
        partner = self.env["res.partner"].sudo().browse(int(partner_id or 0)).exists()
        if not partner:
            raise ValidationError(self.env._("Choose the customer."))
        return partner

    # ------------------------------------------------------------ posting
    @api.model
    def _post(self, account, kind, points=0, hold=0, op_key=None, **values):
        """Book one operation on a locked account; a repeated key is ignored.

        :return: the move (the existing one for a repeated key)
        """
        Move = self.env["billo.loyalty.move"].sudo()
        existing = Move.search([("op_key", "=", op_key)], limit=1)
        if existing:
            return existing
        rule = self._rule()
        move = Move.create(dict(values, account_id=account.id, kind=kind, points=int(points), hold=int(hold),
                                amount=int(points or hold) * rule.point_value, op_key=op_key))
        if points or hold:
            account.with_context(billo_loyalty_post=True).write(
                {"balance": account.balance + int(points), "hold": account.hold + int(hold)})
        return move

    @api.model
    def _active_reserves(self, account, order_uuid):
        return self.env["billo.loyalty.move"].sudo().search([
            ("account_id", "=", account.id), ("kind", "=", "reserve"),
            ("order_uuid", "=", order_uuid), ("reserve_state", "=", "active")])

    @api.model
    def _release_reserves(self, account, reserves, reason):
        for reserve in reserves:
            self._post(account, "release", hold=-reserve.hold, op_key=f"release:{reserve.id}",
                       reserve_id=reserve.id, order_uuid=reserve.order_uuid, company_id=reserve.company_id.id,
                       pos_config_id=reserve.pos_config_id.id, reason=reason)
            reserve.with_context(billo_loyalty_post=True).write({"reserve_state": "released"})

    # ------------------------------------------------------------ cash desk
    @api.model
    def pos_info(self, partner_id, config_id):
        """Bonus of the customer at the cash desk."""
        self._check_cashier()
        self._config(config_id)
        partner = self._partner(partner_id)
        rule = self._rule()
        account = self.env["billo.loyalty.account"].sudo().search([("partner_id", "=", partner.id)], limit=1)
        balance = account.balance if account else 0
        available = account.available if account else 0
        return {
            "enabled": rule.enabled,
            "balance": balance,
            "available": max(0, available),
            "point_value": rule.point_value,
            "available_amount": max(0, available) * rule.point_value,
            "accrual_percent": rule.accrual_percent,
            "max_redeem_percent": rule.max_redeem_percent,
        }

    @api.model
    def reserve(self, partner_id, amount, order_uuid, config_id, order_total):
        """Reserve points for a sale (replaces an earlier reservation of it).

        Serialized per account: of two cash desks spending the same points
        only one gets them.
        """
        self._check_cashier()
        config = self._config(config_id)
        partner = self._partner(partner_id)
        rule = self._rule()
        if not rule.enabled:
            raise UserError(self.env._("The bonus program is switched off."))
        order_uuid = str(order_uuid or "").strip()
        if not order_uuid or len(order_uuid) > 64:
            raise ValidationError(self.env._("Invalid sale."))
        try:
            amount = float(amount or 0)
            order_total = float(order_total or 0)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid amount.")) from None
        points = int(amount // rule.point_value)
        if points <= 0:
            raise ValidationError(self.env._("Enter the amount to pay with bonus."))
        if points * rule.point_value > order_total * rule.max_redeem_percent / 100 + 1e-6:
            raise ValidationError(self.env._(
                "Bonus can pay at most %s%% of the check.", rule.max_redeem_percent))
        Account = self.env["billo.loyalty.account"]
        account = Account._for_partner(partner)
        self._release_reserves(account, self._active_reserves(account, order_uuid), "replaced")
        if account.available < points:
            raise UserError(self.env._("Not enough bonus: %(available)s available.",
                                       available=max(0, account.available)))
        count = self.env["billo.loyalty.move"].sudo().search_count(
            [("order_uuid", "=", order_uuid), ("kind", "=", "reserve")])
        move = self._post(account, "reserve", hold=points, op_key=f"reserve:{order_uuid}:{count + 1}",
                          order_uuid=order_uuid, company_id=config.company_id.id, pos_config_id=config.id,
                          reserve_state="active", reason="cash desk")
        return {"reserve_id": move.id, "points": points, "amount": points * rule.point_value,
                "available": max(0, account.available)}

    @api.model
    def release(self, partner_id, order_uuid, config_id):
        """The cashier removed the bonus from the sale."""
        self._check_cashier()
        self._config(config_id)
        partner = self._partner(partner_id)
        account = self.env["billo.loyalty.account"].sudo().search([("partner_id", "=", partner.id)], limit=1)
        if account:
            account = self.env["billo.loyalty.account"]._for_partner(partner)
            self._release_reserves(account, self._active_reserves(account, str(order_uuid or "")), "cancelled")
        return True

    @api.model
    def refund_info(self, order_id, config_id):
        """Bonus paid in a sale that is being returned (for the return screen)."""
        self._check_cashier()
        self._config(config_id)
        order = self.env["pos.order"].sudo().browse(int(order_id or 0)).exists()
        if not order or order.company_id not in self.env.user.company_ids:
            return {"bonus_paid": 0.0, "bonus_returned": 0.0, "total": 0.0}
        paid = sum(order.payment_ids.filtered("payment_method_id.billo_is_bonus").mapped("amount"))
        refunds = self.env["pos.order"].sudo().search([("lines.refunded_orderline_id.order_id", "=", order.id),
                                                       ("state", "in", PAID_STATES)])
        returned = -sum(refunds.payment_ids.filtered("payment_method_id.billo_is_bonus").mapped("amount"))
        return {"bonus_paid": paid, "bonus_returned": returned, "total": order.amount_total}

    # ------------------------------------------------------------ booking of sales
    @api.model
    def _book_order(self, order):
        """Book the bonus of a saved, paid POS order once (idempotent)."""
        order = order.sudo()
        if order.billo_loyalty_done or order.state not in PAID_STATES:
            return
        partner = order.partner_id.commercial_partner_id if order.partner_id else order.partner_id
        if not partner:
            order.billo_loyalty_done = True
            return
        rule = self._rule()
        account = self.env["billo.loyalty.account"]._for_partner(partner)
        common = {"company_id": order.company_id.id, "pos_config_id": order.config_id.id,
                  "pos_order_id": order.id, "order_uuid": order.uuid}
        bonus_money = sum(order.payment_ids.filtered("payment_method_id.billo_is_bonus").mapped("amount"))
        bonus_points = int(round(bonus_money / rule.point_value))
        origin = order.refunded_order_id
        if origin and order.amount_total < 0:
            self._book_return(account, order, origin, bonus_points, common)
        else:
            if bonus_points > 0:
                reserves = self._active_reserves(account, order.uuid)
                held = sum(reserves.mapped("hold"))
                reason = "cash desk" if reserves else "no reservation"
                self._post(account, "redeem", points=-bonus_points, hold=-held, op_key=f"redeem:{order.uuid}",
                           reserve_id=reserves[:1].id, reason=reason, **common)
                reserves.with_context(billo_loyalty_post=True).write({"reserve_state": "redeemed"})
                if not reserves:
                    _logger.warning("Bonus spent without a reservation: order %s", order.name)
            accrual = self._accrual_points(order, rule, bonus_money)
            if accrual > 0 and rule.enabled:
                expire = fields.Date.context_today(self) + timedelta(days=rule.expiry_days) if rule.expiry_days else False
                self._post(account, "accrual", points=accrual, op_key=f"accrual:{order.uuid}",
                           expire_date=expire, reason="sale", **common)
        order.billo_loyalty_done = True

    @api.model
    def _eligible_amount(self, order, rule):
        return sum(line.price_subtotal_incl for line in order.lines if not rule._excluded(line.product_id))

    @api.model
    def _accrual_points(self, order, rule, bonus_money):
        total = order.amount_total
        if total <= 0 or total < rule.min_order:
            return 0
        eligible = max(0.0, self._eligible_amount(order, rule))
        # Bonus pays for the eligible part in proportion; no accrual on it.
        base = max(0.0, (total - bonus_money) * min(1.0, eligible / total))
        return rule._round_points(base * rule.accrual_percent / 100 / rule.point_value)

    @api.model
    def _book_return(self, account, order, origin, bonus_points, common):
        Move = self.env["billo.loyalty.move"].sudo()
        common = dict(common, origin_order_id=origin.id)
        # 1. points spent in the sale come back with the bonus part of the refund
        if bonus_points < 0:
            spent = -sum(Move.search([("pos_order_id", "=", origin.id), ("kind", "=", "redeem")]).mapped("points"))
            back_before = sum(Move.search([("origin_order_id", "=", origin.id), ("kind", "=", "reversal"),
                                           ("reason", "=", "return of spent bonus")]).mapped("points"))
            back = min(-bonus_points, max(0, spent - back_before))
            if back:
                self._post(account, "reversal", points=back, op_key=f"return-spent:{order.uuid}",
                           reason="return of spent bonus", **common)
        # 2. accrued points of the sale are taken back in proportion
        accrued = sum(Move.search([("pos_order_id", "=", origin.id), ("kind", "=", "accrual")]).mapped("points"))
        if accrued > 0 and origin.amount_total > 0:
            taken_before = -sum(Move.search([("origin_order_id", "=", origin.id), ("kind", "=", "reversal"),
                                             ("reason", "=", "return of accrued bonus")]).mapped("points"))
            ratio = min(1.0, abs(order.amount_total) / origin.amount_total)
            take = min(int(round(accrued * ratio)), accrued - taken_before)
            if take > 0:
                # May leave a negative balance when the points were already spent.
                self._post(account, "reversal", points=-take, op_key=f"return-accrued:{order.uuid}",
                           reason="return of accrued bonus", **common)

    # ------------------------------------------------------------ scheduled jobs
    @api.model
    def _cron_maintenance(self):
        rule = self._rule()
        limit = fields.Datetime.now() - timedelta(minutes=rule.reserve_minutes)
        old = self.env["billo.loyalty.move"].sudo().search(
            [("kind", "=", "reserve"), ("reserve_state", "=", "active"), ("create_date", "<", limit)], limit=500)
        for account in old.account_id:
            account = self.env["billo.loyalty.account"]._for_partner(account.partner_id)
            self._release_reserves(account, old.filtered(lambda m: m.account_id == account), "expired reservation")
        pending = self.env["pos.order"].sudo().search(
            [("billo_loyalty_done", "=", False), ("state", "in", PAID_STATES)], limit=500, order="id")
        for order in pending:
            try:
                with self.env.cr.savepoint():
                    self._book_order(order)
            except Exception:
                _logger.exception("Bonus booking failed for order %s", order.name)

    @api.model
    def _cron_expire(self):
        today = fields.Date.context_today(self)
        Move = self.env["billo.loyalty.move"].sudo()
        groups = Move._read_group([("kind", "=", "accrual"), ("expire_date", "<=", today)], ["account_id"], ["points:sum"])
        for account, due in groups:
            account = self.env["billo.loyalty.account"]._for_partner(account.partner_id)
            due = sum(Move.search([("account_id", "=", account.id), ("kind", "=", "accrual"),
                                   ("expire_date", "<=", today)]).mapped("points"))
            # FIFO: everything spent or expired so far is counted against the oldest points.
            used = -sum(Move.search([("account_id", "=", account.id), ("points", "<", 0)]).mapped("points"))
            amount = min(due - used, account.balance)
            if amount > 0:
                self._post(account, "expire", points=-amount, op_key=f"expire:{account.id}:{today}",
                           reason="expired")

    # ------------------------------------------------------------ page
    @api.model
    def _rule_info(self, rule):
        return {
            "enabled": rule.enabled,
            "accrual_percent": rule.accrual_percent,
            "point_value": rule.point_value,
            "min_order": rule.min_order,
            "max_redeem_percent": rule.max_redeem_percent,
            "expiry_days": rule.expiry_days,
            "rounding": rule.rounding,
            "reserve_minutes": rule.reserve_minutes,
            "excluded_categ_ids": [{"id": c.id, "name": c.complete_name} for c in rule.excluded_categ_ids],
            "excluded_products": [{"id": p.id, "name": p.display_name} for p in rule.excluded_product_ids],
        }

    @api.model
    def _move_info(self, move):
        crm = self.env["billo.crm"]
        return {
            "id": move.id,
            "date": fields.Datetime.to_string(move.create_date),
            "customer": crm._short_name(move.partner_id.name or ""),
            "partner_id": move.partner_id.id,
            "branch": move.company_id.name or "",
            "cash_desk": move.pos_config_id.name or "",
            "order": move.pos_order_id.pos_reference or move.pos_order_id.name or "",
            "kind": move.kind,
            "points": move.points,
            "hold": move.hold,
            "amount": move.amount,
            "reason": move.reason or "",
            "user": move.user_id.name or "",
        }

    @api.model
    def get_dashboard(self, date_from=None, date_to=None):
        self._check_viewer()
        rule = self._rule()
        companies = self.env.user.company_ids
        today = fields.Date.context_today(self)
        date_from = fields.Date.to_date(date_from) if date_from else today.replace(day=1)
        date_to = fields.Date.to_date(date_to) if date_to else today
        if date_from > date_to:
            raise ValidationError(self.env._("The start date is after the end date."))
        start = fields.Datetime.to_datetime(date_from)
        end = fields.Datetime.to_datetime(date_to) + timedelta(days=1)
        Move = self.env["billo.loyalty.move"].sudo()
        Account = self.env["billo.loyalty.account"].sudo()
        period = [("create_date", ">=", start), ("create_date", "<", end)]
        rows = {}
        for company, kind, points in Move._read_group(
                period + [("company_id", "in", companies.ids), ("kind", "in", ("accrual", "redeem", "reversal", "expire"))],
                ["company_id", "kind"], ["points:sum"]):
            row = rows.setdefault(company.id, {"company_id": company.id, "branch": company.name,
                                               "earned": 0, "spent": 0, "returned": 0})
            if kind == "accrual":
                row["earned"] += points
            elif kind == "redeem":
                row["spent"] += -points
            elif kind == "reversal":
                row["returned"] += points
        branches = sorted(rows.values(), key=lambda r: r["branch"])
        for row in branches:
            row["net"] = row["earned"] - row["spent"] + row["returned"]
        moves = Move.search([("company_id", "in", companies.ids + [False]), ("kind", "!=", "reserve"),
                             ("kind", "!=", "release")], limit=20)
        earned = sum(r["earned"] for r in branches)
        spent = sum(r["spent"] for r in branches)
        return {
            "rule": self._rule_info(rule),
            "can_edit": self.env.user.has_group("billo_core.group_billo_network_head"),
            "date_from": fields.Date.to_string(date_from),
            "date_to": fields.Date.to_string(date_to),
            "kpi": {
                "customers": Account.search_count([("balance", ">", 0)]),
                "active_points": sum(Account.search([("balance", ">", 0)]).mapped("balance")),
                "earned": earned,
                "spent": spent,
            },
            "point_value": rule.point_value,
            "branches": branches,
            "moves": [self._move_info(m) for m in moves],
        }

    @api.model
    def save_rule(self, vals):
        self._check_head()
        vals = vals or {}
        rule = self._rule()
        allowed = ("enabled", "accrual_percent", "point_value", "min_order", "max_redeem_percent",
                   "expiry_days", "rounding", "reserve_minutes")
        values = {}
        try:
            for key in allowed:
                if key not in vals:
                    continue
                if key == "enabled":
                    values[key] = bool(vals[key])
                elif key == "rounding":
                    values[key] = str(vals[key])
                elif key in ("expiry_days", "reserve_minutes"):
                    values[key] = int(vals[key])
                else:
                    values[key] = float(vals[key])
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Check the numbers.")) from None
        if "excluded_categ_ids" in vals:
            values["excluded_categ_ids"] = [(6, 0, [int(i) for i in vals["excluded_categ_ids"] or []])]
        if "excluded_product_ids" in vals:
            values["excluded_product_ids"] = [(6, 0, [int(i) for i in vals["excluded_product_ids"] or []])]
        rule.write(values)
        return self._rule_info(rule)

    @api.model
    def rule_options(self, query=""):
        """Categories and (searched) products for the "excluded" lists."""
        self._check_head()
        categs = self.env["product.category"].sudo().search([], order="complete_name", limit=200)
        products = self.env["product.template"]
        query = (query or "").strip()
        if len(query) >= 2:
            products = self.env["product.template"].search(
                ["|", ("name", "ilike", query), ("barcode", "ilike", query)], limit=10)
        return {
            "categories": [{"id": c.id, "name": c.complete_name} for c in categs],
            "products": [{"id": p.id, "name": p.display_name} for p in products],
        }

    @api.model
    def get_customer(self, phone):
        """Balance and operations of a customer found by phone."""
        self._check_viewer()
        e164 = normalize_phone(phone)
        if not e164:
            raise ValidationError(self.env._("Enter a valid phone number."))
        partner = self.env["res.partner"].sudo().search([("billo_phone", "=", e164)], limit=1)
        if not partner:
            return {"found": False}
        account = self.env["billo.loyalty.account"].sudo().search([("partner_id", "=", partner.id)], limit=1)
        moves = account.move_ids[:50] if account else self.env["billo.loyalty.move"]
        rule = self._rule()
        return {
            "found": True,
            "partner_id": partner.id,
            "name": partner.name,
            "balance": account.balance if account else 0,
            "hold": account.hold if account else 0,
            "point_value": rule.point_value,
            "moves": [self._move_info(m) for m in moves],
        }

    @api.model
    def adjust(self, partner_id, points, reason, op_key):
        """Manual correction of a balance by the head of the network."""
        self._check_head()
        partner = self._partner(partner_id)
        try:
            points = int(points)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Enter the number of points.")) from None
        reason = (reason or "").strip()
        if not points:
            raise ValidationError(self.env._("Enter the number of points."))
        if not reason:
            raise ValidationError(self.env._("Write the reason of the correction."))
        op_key = str(op_key or "").strip()
        if not op_key or len(op_key) > 100:
            raise ValidationError(self.env._("Invalid request."))
        account = self.env["billo.loyalty.account"]._for_partner(partner)
        if points < 0 and account.available + points < 0:
            raise UserError(self.env._("Not enough bonus: %(available)s available.", available=max(0, account.available)))
        self._post(account, "adjustment", points=points, op_key=f"adjust:{op_key}",
                   company_id=self.env.company.id, reason=reason[:200])
        return self.get_customer(partner.billo_phone)

    # ------------------------------------------------------------ setup
    @api.model
    def _bonus_journal(self, company):
        Journal = self.env["account.journal"].sudo()
        journal = Journal.search([("company_id", "=", company.id), ("code", "=", "BNS")], limit=1)
        if not journal:
            journal = Journal.with_company(company).create({
                "name": self.env._("Bonus"), "code": "BNS", "type": "bank", "company_id": company.id})
        return journal

    @api.model
    def _bonus_method(self, company):
        Method = self.env["pos.payment.method"].sudo()
        method = Method.search([("company_id", "=", company.id), ("billo_is_bonus", "=", True)], limit=1)
        if not method:
            method = Method.with_company(company).create({
                "name": self.env._("Bonus"), "journal_id": self._bonus_journal(company).id,
                "company_id": company.id, "billo_is_bonus": True})
        return method

    @api.model
    def _ensure_bonus_methods(self, configs):
        for config in configs.sudo():
            if config.payment_method_ids.filtered("billo_is_bonus"):
                continue
            if not self.env["account.journal"].sudo().search_count(
                    [("company_id", "=", config.company_id.id), ("type", "=", "bank")], limit=1):
                continue  # no chart of accounts yet: added with the first cash desk setup
            try:
                with self.env.cr.savepoint():
                    config.payment_method_ids = [(4, self._bonus_method(config.company_id).id)]
            except Exception:
                _logger.warning("Bonus payment method not added to %s (open shift?)", config.name, exc_info=True)
