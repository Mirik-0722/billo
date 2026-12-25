import hashlib
import hmac
import json
import logging
from contextlib import contextmanager

import psycopg2

from odoo import api, fields, models
from odoo.modules import module as odoo_module
from odoo.exceptions import AccessError, UserError, ValidationError

from .adapters import ADAPTERS, TerminalError, TerminalTimeout, mask_card, sanitize

_logger = logging.getLogger(__name__)

STATES = [
    ("created", "Created"),
    ("pending", "Sent to the terminal"),
    ("approved", "Approved"),
    ("declined", "Declined"),
    ("unknown", "Unknown"),
]
OPEN_STATES = ("created", "pending", "unknown")
FINAL_STATES = ("approved", "declined")
ALLOWED = {
    "created": {"pending", "approved", "declined", "unknown"},
    "pending": {"approved", "declined", "unknown", "pending"},
    "unknown": {"approved", "declined", "unknown", "pending"},
    "approved": set(),
    "declined": set(),
}


class BilloTerminal(models.Model):
    """Bank terminal of a cash desk."""

    _name = "billo.terminal"
    _description = "Billo bank terminal"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", required=True, ondelete="cascade")
    pos_config_id = fields.Many2one("pos.config", "Cash desk", required=True, ondelete="cascade")
    provider = fields.Selection([("demo", "DEMO (test environment only)")], required=True, default="demo")
    bank = fields.Char()
    model = fields.Char("Terminal model")
    connection = fields.Selection([("agent", "Local agent at the cash desk"), ("cloud", "Provider cloud API")],
                                  default="cloud", required=True)
    endpoint = fields.Char("Agent / API address")
    test_mode = fields.Boolean("Test environment", default=True)
    amount_unit = fields.Selection([("tiyin", "Tiyin (×100)"), ("som", "So‘m")], default="tiyin", required=True)
    supports_refund = fields.Boolean("Refunds", default=True)
    supports_status = fields.Boolean("Status query", default=True)
    timeout = fields.Integer("Answer timeout (s)", default=60)
    secret = fields.Char("Secret key", groups="base.group_system", copy=False)
    demo_scenario = fields.Selection([
        ("approve", "Approve"), ("decline", "Decline"),
        ("timeout_approve", "No answer, then approved"), ("timeout_decline", "No answer, then declined"),
    ], default="approve", required=True)

    _desk_unique = models.UniqueIndex("(pos_config_id) WHERE active", "A cash desk has one bank terminal.")

    @api.constrains("provider", "test_mode")
    def _check_test_only(self):
        for terminal in self:
            adapter = ADAPTERS.get(terminal.provider)
            if adapter and adapter.test_only and not terminal.test_mode:
                raise ValidationError(self.env._("The DEMO provider works in the test environment only."))

    @api.constrains("company_id", "pos_config_id")
    def _check_company(self):
        for terminal in self:
            if terminal.pos_config_id.company_id != terminal.company_id:
                raise ValidationError(self.env._("The terminal and the cash desk must belong to one branch."))

    def _adapter(self):
        self.ensure_one()
        adapter = ADAPTERS.get(self.provider)
        if not adapter:
            raise UserError(self.env._("The terminal provider is not available."))
        return adapter(self)

    def _secret(self):
        return self.sudo().secret or ""

    def _info(self):
        self.ensure_one()
        return {
            "id": self.id, "name": self.name, "provider": self.provider, "bank": self.bank or "",
            "model": self.model or "", "connection": self.connection, "endpoint": self.endpoint or "",
            "test_mode": self.test_mode, "amount_unit": self.amount_unit, "supports_refund": self.supports_refund,
            "supports_status": self.supports_status, "timeout": self.timeout, "demo_scenario": self.demo_scenario,
            "has_secret": bool(self.sudo().secret), "pos_config_id": self.pos_config_id.id,
            "pos_config": self.pos_config_id.name, "company": self.company_id.name, "active": self.active,
        }


class BilloTerminalPayment(models.Model):
    """One card payment attempt (or refund) at the terminal."""

    _name = "billo.terminal.payment"
    _description = "Billo terminal payment attempt"
    _order = "id desc"

    op_id = fields.Char("Operation ID", required=True, readonly=True)
    kind = fields.Selection([("sale", "Payment"), ("refund", "Refund")], required=True, readonly=True)
    order_uuid = fields.Char(required=True, readonly=True, index=True)
    refund_of_id = fields.Many2one("billo.terminal.payment", "Refund of", readonly=True, ondelete="restrict",
                                   index="btree_not_null")
    terminal_id = fields.Many2one("billo.terminal", required=True, readonly=True, ondelete="restrict")
    pos_config_id = fields.Many2one("pos.config", "Cash desk", readonly=True, ondelete="set null")
    company_id = fields.Many2one("res.company", required=True, readonly=True, ondelete="restrict")
    user_id = fields.Many2one("res.users", readonly=True, ondelete="set null")
    amount = fields.Float(required=True, readonly=True)
    amount_minor = fields.Integer("Amount sent", readonly=True)
    currency_id = fields.Many2one("res.currency", readonly=True)
    state = fields.Selection(STATES, required=True, default="created", readonly=True, index=True)
    provider_tx_id = fields.Char("Provider transaction ID", readonly=True)
    rrn = fields.Char("RRN", readonly=True)
    auth_code = fields.Char(readonly=True)
    card_mask = fields.Char(readonly=True)
    message = fields.Char(readonly=True)
    needs_review = fields.Boolean(readonly=True)
    event_ids = fields.One2many("billo.terminal.event", "payment_id", readonly=True)

    _op_unique = models.UniqueIndex("(op_id)", "This terminal operation already exists.")
    _one_open = models.UniqueIndex(
        "(order_uuid, kind) WHERE state IN ('created', 'pending', 'unknown')",
        "An unfinished terminal payment of this sale already exists.",
    )
    # closing the day: the attempts of one cash desk in a period
    _desk_period_idx = models.Index("(pos_config_id, create_date)")
    # Integrations page: the few attempts a manager must look at
    _review_idx = models.Index("(company_id) WHERE needs_review IS TRUE")

    # Other payment channels (billo_pay: Click, Payme) reuse this attempt
    # logic on their own tables through these three hooks.
    _billo_event_model = "billo.terminal.event"

    def _billo_adapter(self):
        return self.terminal_id._adapter()

    def _billo_supports(self, what):
        """``what``: "status" or "refund"."""
        return bool(self.terminal_id[f"supports_{what}"])

    def write(self, vals):
        if not self.env.context.get("billo_terminal_post"):
            raise UserError(self.env._("Terminal payments cannot be changed."))
        return super().write(vals)

    def unlink(self):
        raise UserError(self.env._("Terminal payments cannot be deleted."))

    # ---------------------------------------------------------------- state
    def _event(self, from_state, to_state, source, note=""):
        self.env[self._billo_event_model].sudo().create({
            "payment_id": self.id, "from_state": from_state, "to_state": to_state, "source": source,
            "note": json.dumps(sanitize(note), ensure_ascii=False)[:1000] if not isinstance(note, str) else sanitize(note)[:1000],
        })

    def _apply(self, result, source):
        """Move to the state of ``result``; final states never change."""
        self.ensure_one()
        result = sanitize(result or {})
        new = result.get("state")
        if new not in dict(STATES):
            new = "unknown"
        old = self.state
        if old in FINAL_STATES:
            if new == old:
                self._event(old, old, source, "repeated answer ignored")
            else:
                self.with_context(billo_terminal_post=True).write({"needs_review": True})
                self._event(old, new, source, f"conflicting answer kept for review: {result.get('message', '')}")
                _logger.warning("Terminal payment %s: conflicting %s answer after %s", self.op_id, new, old)
            return
        if new not in ALLOWED[old]:
            self._event(old, new, source, "transition refused")
            return
        values = {"state": new, "message": (result.get("message") or "")[:200]}
        for key in ("provider_tx_id", "rrn", "auth_code"):
            if result.get(key):
                values[key] = str(result[key])[:64]
        if result.get("card_mask"):
            values["card_mask"] = mask_card(result["card_mask"]) or str(result["card_mask"])[-9:]
        self.with_context(billo_terminal_post=True).write(values)
        self._event(old, new, source, result.get("message") or "")

    def _info(self, **extra):
        self.ensure_one()
        return dict({
            "op_id": self.op_id, "kind": self.kind, "state": self.state, "amount": self.amount,
            "provider_tx_id": self.provider_tx_id or "", "rrn": self.rrn or "", "auth_code": self.auth_code or "",
            "card_mask": self.card_mask or "", "message": self.message or "", "needs_review": self.needs_review,
            "order_uuid": self.order_uuid, "terminal": self.terminal_id.name,
        }, **extra)

    # ---------------------------------------------------------------- access
    @api.model
    def _check_cashier(self):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_cashier"):
            raise AccessError(self.env._("You are not allowed to take card payments."))

    @api.model
    def _desk(self, config_id):
        config = self.env["pos.config"].sudo().browse(int(config_id or 0)).exists()
        if not config or config.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("This cash desk is not available."))
        return config

    @api.model
    def _terminal_of(self, config):
        return self.env["billo.terminal"].sudo().search([("pos_config_id", "=", config.id)], limit=1)

    @staticmethod
    def _key(value, name):
        value = str(value or "").strip()
        if not value or len(value) > 64:
            raise ValidationError(f"Invalid {name}.")
        return value

    # ---------------------------------------------------------------- cash desk API
    @api.model
    def pos_terminal(self, config_id):
        """Terminal of the cash desk for the POS (no secret)."""
        self._check_cashier()
        terminal = self._terminal_of(self._desk(config_id))
        if not terminal:
            return False
        return {"id": terminal.id, "name": terminal.name, "test_mode": terminal.test_mode,
                "supports_refund": terminal.supports_refund, "supports_status": terminal.supports_status}

    @api.model
    def order_state(self, config_id, order_uuid):
        """Unfinished or approved attempts of a sale (after a refresh of the page)."""
        self._check_cashier()
        self._desk(config_id)
        payments = self.sudo().search([("order_uuid", "=", str(order_uuid or "")), ("kind", "=", "sale"),
                                       ("company_id", "in", self.env.user.company_ids.ids)])
        return [p._info() for p in payments if p.state in OPEN_STATES + ("approved",)]

    @contextmanager
    def _own_transaction(self):
        """Work committed at once, independent of the request (a savepoint in tests)."""
        if odoo_module.current_test:
            with self.env.cr.savepoint():
                yield self.env(su=True)
            return
        with self.env.registry.cursor() as cr:
            yield self.env(cr=cr, su=True)

    def _register_attempt(self, values, order_uuid):
        """Create the attempt and commit it before the bank is called.

        A partial unique index allows one unfinished attempt per sale, so two
        clicks (or two cash desks) cannot start two charges.

        :return: (payment id, info of an earlier attempt to return instead | None)
        """
        def earlier(env):
            Payment = env[self._name]
            existing = Payment.search([("op_id", "=", values["op_id"])], limit=1)
            if existing:
                return existing._info(repeated=True)
            open_ = Payment.search([("order_uuid", "=", order_uuid), ("kind", "=", values["kind"]),
                                    ("state", "in", OPEN_STATES)], limit=1)
            if open_:
                return open_._info(blocked=True)
            if values["kind"] == "sale":
                approved = Payment.search([("order_uuid", "=", order_uuid), ("kind", "=", "sale"),
                                           ("state", "=", "approved")], limit=1)
                if approved:
                    # Paid already (page refreshed): use it, never charge twice.
                    return approved._info(repeated=True)
            return None

        try:
            with self._own_transaction() as env:
                found = earlier(env)
                if found:
                    return None, found
                payment = env[self._name].create(dict(values, state="created"))
                payment._apply({"state": "pending", "message": "sent to the terminal"}, "pos")
                env.flush_all()
                return payment.id, None
        except psycopg2.IntegrityError:
            with self._own_transaction() as env:
                return None, earlier(env) or {"state": "unknown", "blocked": True, "op_id": values["op_id"],
                                              "amount": values["amount"], "message": ""}

    def _run(self, payment_id, operation, source):
        """Call the provider and store its answer (committed at once)."""
        with self._own_transaction() as env:
            payment = env[self._name].browse(payment_id)
            adapter = payment._billo_adapter()
            try:
                result = getattr(adapter, operation)(payment)
            except TerminalTimeout as error:
                result = {"state": "unknown", "message": str(error)[:200]}
            except TerminalError as error:
                result = {"state": "declined", "message": str(error)[:200]}
            except Exception:
                _logger.exception("Terminal %s failed for %s", operation, payment.op_id)
                result = {"state": "unknown", "message": "terminal error"}
            payment._apply(result, source)
            env.flush_all()
            return payment._info()

    @api.model
    def pay(self, config_id, order_uuid, amount, op_id):
        """Send a card payment to the terminal of the cash desk."""
        self._check_cashier()
        config = self._desk(config_id)
        terminal = self._terminal_of(config)
        if not terminal:
            raise UserError(self.env._("This cash desk has no bank terminal."))
        order_uuid = self._key(order_uuid, "sale")
        op_id = self._key(op_id, "operation")
        try:
            amount = round(float(amount), 2)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid amount.")) from None
        if amount <= 0:
            raise ValidationError(self.env._("The amount must be positive."))
        adapter = terminal._adapter()
        payment_id, earlier = self._register_attempt({
            "op_id": op_id, "kind": "sale", "order_uuid": order_uuid, "terminal_id": terminal.id,
            "pos_config_id": config.id, "company_id": config.company_id.id, "user_id": self.env.uid,
            "amount": amount, "amount_minor": adapter.minor(amount), "currency_id": config.currency_id.id,
        }, order_uuid)
        if earlier:
            return earlier
        return self._run(payment_id, "start", "terminal")

    @api.model
    def check_status(self, op_id):
        """Ask the provider about an unfinished attempt."""
        self._check_cashier()
        payment = self.sudo().search([("op_id", "=", str(op_id or "")),
                                      ("company_id", "in", self.env.user.company_ids.ids)], limit=1)
        if not payment:
            raise UserError(self.env._("Terminal operation not found."))
        if payment.state not in OPEN_STATES:
            return payment._info()
        if not payment._billo_supports("status"):
            return payment._info(message=self.env._("The terminal has no status query: check the bank slip with the manager."))
        return self._run(payment.id, "status", "status")

    @api.model
    def resolve_manually(self, op_id, state, note):
        """A manager closes an unknown attempt after checking the bank slip / statement."""
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_branch_manager"):
            raise AccessError(self.env._("Only a manager closes an unknown payment."))
        if state not in FINAL_STATES:
            raise ValidationError(self.env._("Choose approved or declined."))
        note = (note or "").strip()
        if not note:
            raise ValidationError(self.env._("Write how it was checked."))
        payment = self.sudo().search([("op_id", "=", str(op_id or "")),
                                      ("company_id", "in", self.env.user.company_ids.ids)], limit=1)
        if not payment or payment.state not in OPEN_STATES:
            raise UserError(self.env._("Only an unfinished payment can be closed."))
        payment._apply({"state": state, "message": f"manual: {note}"[:200]}, "manual")
        return payment._info()

    @api.model
    def refund(self, config_id, refund_order_uuid, origin_order_uuid, amount, op_id):
        """Give card money back for a return of a sale paid at a terminal."""
        self._check_cashier()
        config = self._desk(config_id)
        refund_order_uuid = self._key(refund_order_uuid, "return")
        op_id = self._key(op_id, "operation")
        try:
            amount = round(float(amount), 2)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid amount.")) from None
        sale = self.sudo().search([("order_uuid", "=", str(origin_order_uuid or "")), ("kind", "=", "sale"),
                                   ("state", "=", "approved"),
                                   ("company_id", "in", self.env.user.company_ids.ids)], limit=1)
        if not sale:
            raise UserError(self.env._("The sale was not paid at a terminal: return the money in cash."))
        terminal = sale.terminal_id
        if not terminal.supports_refund:
            raise UserError(self.env._("This terminal cannot refund: return the money in cash."))
        refunded = sum(self.sudo().search([("refund_of_id", "=", sale.id), ("state", "in", ("approved",) + OPEN_STATES)])
                       .filtered(lambda p: p.op_id != op_id).mapped("amount"))
        if amount <= 0 or amount > sale.amount - refunded + 0.001:
            raise ValidationError(self.env._("At most %(amount)s can be refunded to the card.",
                                             amount=round(sale.amount - refunded, 2)))
        adapter = terminal._adapter()
        payment_id, earlier = self._register_attempt({
            "op_id": op_id, "kind": "refund", "order_uuid": refund_order_uuid, "refund_of_id": sale.id,
            "terminal_id": terminal.id, "pos_config_id": config.id, "company_id": config.company_id.id,
            "user_id": self.env.uid, "amount": amount, "amount_minor": adapter.minor(amount),
            "currency_id": config.currency_id.id,
        }, refund_order_uuid)
        if earlier:
            return earlier
        return self._run(payment_id, "refund", "terminal")

    @api.model
    def shift_reconcile(self, config_id):
        """Terminal totals versus POS card payments of the current (or last) shift."""
        self.env["billo.workspace"]._billo_check_user()
        config = self._desk(config_id)
        session = config.current_session_id or self.env["pos.session"].sudo().search(
            [("config_id", "=", config.id)], order="id desc", limit=1)
        return self._reconcile(session)

    def _reconcile(self, session):
        if not session:
            return {"terminal": 0.0, "pos": 0.0, "difference": 0.0, "unknown": 0, "review": 0}
        start = session.start_at or session.create_date
        end = session.stop_at or fields.Datetime.now()
        payments = self.sudo().search([("pos_config_id", "=", session.config_id.id), ("create_date", ">=", start),
                                       ("create_date", "<=", end)])
        approved = payments.filtered(lambda p: p.state == "approved")
        terminal_total = sum(approved.filtered(lambda p: p.kind == "sale").mapped("amount")) - \
            sum(approved.filtered(lambda p: p.kind == "refund").mapped("amount"))
        card = session.order_ids.payment_ids.filtered(
            lambda p: self.env["billo.pos"]._is_card_method(p.payment_method_id))
        pos_total = sum(card.mapped("amount"))
        return {
            "terminal": round(terminal_total, 2), "pos": round(pos_total, 2),
            "difference": round(terminal_total - pos_total, 2),
            "unknown": len(payments.filtered(lambda p: p.state in OPEN_STATES)),
            "review": len(payments.filtered("needs_review")),
        }

    # ---------------------------------------------------------------- provider callback
    @api.model
    def _callback(self, terminal_id, raw_body, signature):
        """Signed provider notification; repeated or conflicting ones change nothing."""
        terminal = self.env["billo.terminal"].sudo().browse(int(terminal_id)).exists()
        secret = terminal._secret() if terminal else ""
        expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest() if secret else ""
        if not secret or not hmac.compare_digest(expected, str(signature or "")):
            raise AccessError("bad signature")
        data = json.loads(raw_body or b"{}")
        payment = self.sudo().search([("op_id", "=", str(data.get("op_id") or "")),
                                      ("terminal_id", "=", terminal.id)], limit=1)
        if not payment:
            raise UserError("unknown operation")
        payment._apply(data, "callback")
        return payment.state

    # ---------------------------------------------------------------- scheduled job
    @api.model
    def _cron_check_unfinished(self):
        limit = fields.Datetime.subtract(fields.Datetime.now(), minutes=2)
        for payment in self.sudo().search([("state", "in", OPEN_STATES), ("create_date", "<", limit)], limit=100):
            if payment._billo_supports("status"):
                self._run(payment.id, "status", "cron")


class BilloTerminalEvent(models.Model):
    """History of a terminal payment (immutable)."""

    _name = "billo.terminal.event"
    _description = "Billo terminal payment history"
    _order = "id"

    payment_id = fields.Many2one("billo.terminal.payment", required=True, index=True, ondelete="cascade", readonly=True)
    from_state = fields.Char(readonly=True)
    to_state = fields.Char(readonly=True)
    source = fields.Selection([("pos", "Cash desk"), ("terminal", "Terminal"), ("status", "Status query"),
                               ("callback", "Provider callback"), ("cron", "Scheduled check"),
                               ("manual", "Manager")], readonly=True)
    note = fields.Char(readonly=True)

    def write(self, vals):
        raise UserError(self.env._("The history cannot be changed."))


class BilloTerminalSettings(models.AbstractModel):
    """Integration card “Bank terminal”: settings of the head of the network."""

    _name = "billo.terminal.settings"
    _description = "Billo terminal settings API"

    @api.model
    def get_settings(self):
        self.env["billo.integrations"]._check_admin()
        companies = self.env.user.company_ids
        desks = self.env["pos.config"].sudo().search([("company_id", "in", companies.ids)], order="company_id, name")
        terminals = self.env["billo.terminal"].sudo().with_context(active_test=False).search(
            [("company_id", "in", companies.ids)])
        Payment = self.env["billo.terminal.payment"].sudo()
        problems = Payment.search([("company_id", "in", companies.ids), "|", ("state", "in", OPEN_STATES),
                                   ("needs_review", "=", True)], limit=50)
        return {
            "desks": [{"id": d.id, "name": d.name, "company": d.company_id.name,
                       "terminal": (terminals.filtered(lambda t, d=d: t.pos_config_id == d and t.active)[:1]._info()
                                    if terminals.filtered(lambda t, d=d: t.pos_config_id == d and t.active) else False)}
                      for d in desks],
            "providers": [{"value": k, "label": v} for k, v in self.env["billo.terminal"]._fields["provider"].selection],
            "problems": [p._info(date=fields.Datetime.to_string(p.create_date), desk=p.pos_config_id.name) for p in problems],
        }

    @api.model
    def save_terminal(self, config_id, vals):
        self.env["billo.integrations"]._check_admin()
        config = self.env["pos.config"].sudo().browse(int(config_id or 0)).exists()
        if not config or config.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("This cash desk is not available."))
        vals = vals or {}
        Terminal = self.env["billo.terminal"].sudo()
        terminal = Terminal.search([("pos_config_id", "=", config.id)], limit=1)
        if vals.get("remove"):
            terminal.active = False
            return self.get_settings()
        name = (vals.get("name") or "").strip() or f"{config.name} terminal"
        values = {
            "name": name[:60], "company_id": config.company_id.id, "pos_config_id": config.id,
            "provider": vals.get("provider") or "demo", "bank": (vals.get("bank") or "")[:60],
            "model": (vals.get("model") or "")[:60], "connection": vals.get("connection") or "cloud",
            "endpoint": (vals.get("endpoint") or "")[:200], "test_mode": bool(vals.get("test_mode", True)),
            "amount_unit": vals.get("amount_unit") or "tiyin", "supports_refund": bool(vals.get("supports_refund", True)),
            "supports_status": bool(vals.get("supports_status", True)),
            "timeout": max(5, min(300, int(vals.get("timeout") or 60))),
            "demo_scenario": vals.get("demo_scenario") or "approve",
        }
        if vals.get("secret"):
            values["secret"] = str(vals["secret"])[:200]
        if terminal:
            terminal.write(values)
        else:
            Terminal.create(values)
        return self.get_settings()


class BilloIntegrations(models.AbstractModel):
    _inherit = "billo.integrations"

    @api.model
    def _cards(self):
        cards = super()._cards()
        companies = self.env.user.company_ids
        count = self.env["billo.terminal"].sudo().search_count([("company_id", "in", companies.ids)])
        problems = self.env["billo.terminal.payment"].sudo().search_count(
            [("company_id", "in", companies.ids), "|", ("state", "in", OPEN_STATES), ("needs_review", "=", True)])
        demo = self.env["billo.terminal"].sudo().search_count(
            [("company_id", "in", companies.ids), ("provider", "=", "demo")])
        card = {"key": "terminal", "title": self.env._("Bank terminal"), "icon": "card",
                "description": self.env._("Send the payment amount to the terminal and receive the result."),
                "dialog": "terminal", "sequence": 20}
        if problems:
            card.update(status="error", status_label=self.env._("%s unfinished payment(s)", problems))
        elif count:
            card.update(status="warning" if demo else "on",
                        status_label=self.env._("Test (DEMO)") if demo else self.env._("Connected: %s", count))
        else:
            card.update(status="off", status_label=self.env._("Not connected"))
        if demo:
            card["note"] = self.env._("The bank protocol is not confirmed: only the DEMO test terminal works.")
        return cards + [card]


class BilloPos(models.AbstractModel):
    _inherit = "billo.pos"

    @api.model
    def _shift_checks(self, session):
        checks = super()._shift_checks(session)
        if self.env["billo.terminal"].sudo().search_count([("pos_config_id", "=", session.config_id.id)]):
            result = self.env["billo.terminal.payment"].sudo()._reconcile(session)
            checks.append({"key": "terminal", "ok": not result["difference"] and not result["unknown"] and not result["review"],
                           "label": self.env._("Bank terminal"), "pos": result["pos"], "other": result["terminal"],
                           "note": self.env._("unknown: %(u)s, to review: %(r)s", u=result["unknown"], r=result["review"])})
        return checks
