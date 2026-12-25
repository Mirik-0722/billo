import logging

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from odoo.addons.billo_terminal.models.terminal import OPEN_STATES

from .providers import CODE_MAX, CODE_MIN, PROVIDERS

_logger = logging.getLogger(__name__)


def provider_label(code):
    adapter = PROVIDERS.get(code)
    return adapter.label if adapter else (code or "")


def provider_order(code):
    adapter = PROVIDERS.get(code)
    return (adapter.sequence if adapter else 1000, code or "")


class BilloPayAccount(models.Model):
    """Merchant contract of a branch with a payment provider (Click, Payme …)."""

    _name = "billo.pay.account"
    _description = "Billo payment provider account"
    _order = "company_id, provider"

    company_id = fields.Many2one("res.company", "Branch", required=True, ondelete="cascade")
    provider = fields.Char(required=True)
    active = fields.Boolean(default=True)
    environment = fields.Selection([
        ("demo", "DEMO (no real money)"), ("test", "Test environment of the provider"), ("live", "Live"),
    ], required=True, default="demo")
    demo_scenario = fields.Selection([
        ("approve", "Approve"), ("decline", "Decline"),
        ("timeout_approve", "No answer, then approved"), ("timeout_decline", "No answer, then declined"),
    ], default="approve", required=True)
    # Settings of the contract by the keys the provider declares. The secret
    # ones are kept apart: only the server (system group) reads them.
    settings = fields.Json(copy=False)
    secrets = fields.Json(groups="base.group_system", copy=False)
    method_id = fields.Many2one("pos.payment.method", "Payment method", readonly=True, ondelete="set null")

    _company_provider_unique = models.UniqueIndex("(company_id, provider)", "The branch already has this provider.")

    @api.constrains("provider", "environment")
    def _check_provider(self):
        for account in self:
            adapter = PROVIDERS.get(account.provider)
            if not adapter:
                raise ValidationError(self.env._("Unknown payment provider."))
            if account.environment not in adapter.environments:
                raise ValidationError(self.env._(
                    "%s works in DEMO only for now: its protocol is not confirmed with the provider yet.", adapter.label))

    def _adapter(self, customer_code=""):
        self.ensure_one()
        adapter = PROVIDERS.get(self.provider)
        if not adapter:
            raise UserError(self.env._("The payment provider is not available."))
        return adapter(self, customer_code)

    def _values(self):
        """All settings, the secret ones included: for the adapter only."""
        self.ensure_one()
        return dict(self.settings or {}, **(self.sudo().secrets or {}))

    def _info(self):
        """For the settings page: no secret leaves the server, only "is it set"."""
        self.ensure_one()
        adapter = PROVIDERS[self.provider]
        settings, secrets = self.settings or {}, self.sudo().secrets or {}
        missing = [f["key"] for f in adapter.fields
                   if f.get("required") and not (secrets if f.get("secret") else settings).get(f["key"])]
        return {
            "id": self.id, "provider": self.provider, "active": self.active, "environment": self.environment,
            "demo_scenario": self.demo_scenario,
            "values": {f["key"]: settings.get(f["key"]) or "" for f in adapter.fields if not f.get("secret")},
            "secrets": {f["key"]: bool(secrets.get(f["key"])) for f in adapter.fields if f.get("secret")},
            "keys_complete": not missing,
        }

    def _ensure_method(self):
        """Payment method and journal of the provider, on every cash desk of the branch."""
        self.ensure_one()
        adapter = PROVIDERS[self.provider]
        company = self.company_id
        Method = self.env["pos.payment.method"].sudo()
        method = self.method_id or Method.search(
            [("company_id", "=", company.id), ("billo_pay_provider", "=", self.provider)], limit=1)
        if not method:
            Journal = self.env["account.journal"].sudo()
            if not Journal.search_count([("company_id", "=", company.id), ("type", "=", "bank")], limit=1):
                raise UserError(self.env._("Create a cash desk in this branch first."))
            journal = Journal.search([("company_id", "=", company.id), ("code", "=", adapter.journal_code)], limit=1)
            if not journal:
                journal = Journal.with_company(company).create({
                    "name": adapter.label, "type": "bank", "code": adapter.journal_code, "company_id": company.id})
            method = Method.with_company(company).create({
                "name": adapter.label, "journal_id": journal.id, "company_id": company.id,
                "billo_pay_provider": self.provider})
        if self.method_id != method:
            self.sudo().method_id = method
        # Adding a method does not disturb an open day (the cash desk shows it
        # after "Reload"); Odoo itself uses this switch for its online payments.
        desks = self.env["pos.config"].sudo().search([("company_id", "=", company.id)])
        for desk in desks.filtered(lambda d: method not in d.payment_method_ids):
            desk.with_context(bypass_payment_method_ids_forbidden_change=True).payment_method_ids = [(4, method.id)]
        return method


class BilloPayPayment(models.Model):
    """One payment attempt (or refund) through a provider.

    Same rules as a bank terminal attempt (``billo.terminal.payment``, whose
    logic is reused on this table): immutable operation ID, the attempt is
    committed before the provider is called, a lost answer is "unknown" and
    blocks a new charge of the sale until its status is known.
    """

    _name = "billo.pay.payment"
    _inherit = "billo.terminal.payment"
    _description = "Billo provider payment attempt"
    _order = "id desc"
    _billo_event_model = "billo.pay.event"

    terminal_id = fields.Many2one("billo.terminal", required=False, readonly=True, ondelete="set null")
    account_id = fields.Many2one("billo.pay.account", "Provider account", required=True, readonly=True,
                                 ondelete="restrict")
    provider = fields.Char(readonly=True, index=True)
    environment = fields.Char(readonly=True)
    refund_of_id = fields.Many2one("billo.pay.payment", "Refund of", readonly=True, ondelete="restrict",
                                   index="btree_not_null")
    event_ids = fields.One2many("billo.pay.event", "payment_id", readonly=True)

    # ---------------------------------------------------------------- hooks of the shared logic
    def _billo_adapter(self):
        return self.account_id.with_context(active_test=False)._adapter(self.env.context.get("billo_pay_code") or "")

    def _billo_supports(self, what):
        adapter = PROVIDERS.get(self.provider)
        return bool(adapter and getattr(adapter, f"supports_{what}"))

    def _info(self, **extra):
        info = super()._info(**extra)
        info.update(provider=self.provider, provider_label=provider_label(self.provider),
                    terminal=provider_label(self.provider), demo=self.environment == "demo")
        return info

    # ---------------------------------------------------------------- cash desk API
    @api.model
    def pos_terminal(self, config_id):
        return False

    @api.model
    def _accounts_of(self, config):
        accounts = self.env["billo.pay.account"].sudo().search([("company_id", "=", config.company_id.id)])
        return accounts.filtered(lambda a: a.provider in PROVIDERS and a.method_id in config.payment_method_ids) \
            .sorted(lambda a: provider_order(a.provider))

    @api.model
    def pos_providers(self, config_id):
        """Providers the cash desk can take payments with (no keys)."""
        self._check_cashier()
        return [{
            "code": account.provider, "label": provider_label(account.provider), "method_id": account.method_id.id,
            "demo": account.environment == "demo", "refund": PROVIDERS[account.provider].supports_refund,
            "status": PROVIDERS[account.provider].supports_status,
        } for account in self._accounts_of(self._desk(config_id))]

    def _amount(self, amount):
        try:
            return round(float(amount), 2)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid amount.")) from None

    @api.model
    def pay(self, config_id, order_uuid, amount, op_id, provider=None, code=None):
        """Charge the customer through ``provider`` with the payment code he showed."""
        self._check_cashier()
        config = self._desk(config_id)
        account = self._accounts_of(config).filtered(lambda a: a.provider == provider)[:1]
        if not account:
            raise UserError(self.env._("This cash desk does not take %s payments.", provider_label(provider)))
        order_uuid = self._key(order_uuid, "sale")
        op_id = self._key(op_id, "operation")
        code = str(code or "").strip()
        if not CODE_MIN <= len(code) <= CODE_MAX:
            raise ValidationError(self.env._("Scan the payment code in the customer's app."))
        amount = self._amount(amount)
        if amount <= 0:
            raise ValidationError(self.env._("The amount must be positive."))
        payment_id, earlier = self._register_attempt({
            "op_id": op_id, "kind": "sale", "order_uuid": order_uuid, "account_id": account.id,
            "provider": account.provider, "environment": account.environment,
            "pos_config_id": config.id, "company_id": config.company_id.id, "user_id": self.env.uid,
            "amount": amount, "amount_minor": account._adapter().minor(amount), "currency_id": config.currency_id.id,
        }, order_uuid)
        if earlier:
            return earlier
        # The code goes to the provider and nowhere else: not to the database, not to the history.
        return self.with_context(billo_pay_code=code)._run(payment_id, "start", "provider")

    @api.model
    def refund(self, config_id, refund_order_uuid, origin_order_uuid, amount, op_id):
        """Give the money back through the provider the sale was paid with."""
        self._check_cashier()
        config = self._desk(config_id)
        refund_order_uuid = self._key(refund_order_uuid, "return")
        op_id = self._key(op_id, "operation")
        amount = self._amount(amount)
        sale = self.sudo().search([("order_uuid", "=", str(origin_order_uuid or "")), ("kind", "=", "sale"),
                                   ("state", "=", "approved"),
                                   ("company_id", "in", self.env.user.company_ids.ids)], limit=1)
        if not sale:
            raise UserError(self.env._("The sale was not paid with a payment app: return the money in cash."))
        account = sale.account_id
        if not account.active or not sale._billo_supports("refund"):
            raise UserError(self.env._("%s cannot refund now: return the money in cash.", provider_label(sale.provider)))
        refunded = sum(self.sudo().search([("refund_of_id", "=", sale.id), ("state", "in", ("approved",) + OPEN_STATES)])
                       .filtered(lambda p: p.op_id != op_id).mapped("amount"))
        if amount <= 0 or amount > sale.amount - refunded + 0.001:
            raise ValidationError(self.env._("At most %(amount)s can be refunded through %(provider)s.",
                                             amount=round(sale.amount - refunded, 2),
                                             provider=provider_label(sale.provider)))
        payment_id, earlier = self._register_attempt({
            "op_id": op_id, "kind": "refund", "order_uuid": refund_order_uuid, "refund_of_id": sale.id,
            "account_id": account.id, "provider": account.provider, "environment": account.environment,
            "pos_config_id": config.id, "company_id": config.company_id.id, "user_id": self.env.uid,
            "amount": amount, "amount_minor": account._adapter().minor(amount), "currency_id": config.currency_id.id,
        }, refund_order_uuid)
        if earlier:
            return earlier
        return self._run(payment_id, "refund", "provider")

    @api.model
    def paid_with(self, config_id, order_uuid):
        """Provider an earlier sale was paid with (to offer the same way for its return)."""
        self._check_cashier()
        self._desk(config_id)
        sale = self.sudo().search([("order_uuid", "=", str(order_uuid or "")), ("kind", "=", "sale"),
                                   ("state", "=", "approved"),
                                   ("company_id", "in", self.env.user.company_ids.ids)], limit=1)
        return sale.provider if sale and sale.account_id.active else False

    # ---------------------------------------------------------------- closing the day
    @api.model
    def shift_reconcile(self, config_id):
        self.env["billo.workspace"]._billo_check_user()
        config = self._desk(config_id)
        session = config.current_session_id or self.env["pos.session"].sudo().search(
            [("config_id", "=", config.id)], order="id desc", limit=1)
        return self._reconcile(session)

    def _reconcile(self, session):
        """Per provider: what it approved versus what the cash desk recorded."""
        if not session:
            return []
        start = session.start_at or session.create_date
        end = session.stop_at or fields.Datetime.now()
        payments = self.sudo().search([("pos_config_id", "=", session.config_id.id), ("create_date", ">=", start),
                                       ("create_date", "<=", end)])
        lines = session.order_ids.payment_ids.filtered("payment_method_id.billo_pay_provider")
        codes = set(payments.mapped("provider")) | set(lines.mapped("payment_method_id.billo_pay_provider")) \
            | set(self._accounts_of(session.config_id).mapped("provider"))
        rows = []
        for code in sorted(codes, key=provider_order):
            mine = payments.filtered(lambda p, code=code: p.provider == code)
            approved = mine.filtered(lambda p: p.state == "approved")
            total = sum(approved.filtered(lambda p: p.kind == "sale").mapped("amount")) - \
                sum(approved.filtered(lambda p: p.kind == "refund").mapped("amount"))
            pos_total = sum(lines.filtered(lambda l, code=code: l.payment_method_id.billo_pay_provider == code).mapped("amount"))
            rows.append({
                "provider": code, "label": provider_label(code), "provider_total": round(total, 2),
                "pos": round(pos_total, 2), "difference": round(total - pos_total, 2),
                "unknown": len(mine.filtered(lambda p: p.state in OPEN_STATES)),
                "review": len(mine.filtered("needs_review")),
            })
        return rows

    @api.model
    def _callback(self, terminal_id, raw_body, signature):
        # Provider notifications are accepted only with a confirmed protocol.
        raise AccessError("not available")


class BilloPayEvent(models.Model):
    """History of a provider payment (immutable)."""

    _name = "billo.pay.event"
    _inherit = "billo.terminal.event"
    _description = "Billo provider payment history"
    _order = "id"

    payment_id = fields.Many2one("billo.pay.payment", required=True, index=True, ondelete="cascade", readonly=True)
    source = fields.Selection(selection_add=[("provider", "Provider")])


class BilloPaySettings(models.AbstractModel):
    """Integration card “Click / Payme”: providers and their keys per branch."""

    _name = "billo.pay.settings"
    _description = "Billo payment providers settings API"

    def _label(self, lazy):
        return lazy._translate(self.env.lang or "en_US") if hasattr(lazy, "_translate") else str(lazy)

    @api.model
    def _providers(self):
        Account = self.env["billo.pay.account"]
        environments = Account._fields["environment"]._description_selection(self.env)
        return [{
            "code": adapter.code, "label": adapter.label, "refund": adapter.supports_refund,
            "fields": [{"key": f["key"], "label": self._label(f["label"]), "secret": bool(f.get("secret")),
                        "required": bool(f.get("required"))} for f in adapter.fields],
            "environments": [{"value": value, "label": label, "available": value in adapter.environments}
                             for value, label in environments],
        } for adapter in sorted(PROVIDERS.values(), key=lambda a: a.sequence)]

    @api.model
    def get_settings(self):
        self.env["billo.integrations"]._check_admin()
        companies = self.env.user.company_ids
        desks = self.env["pos.config"].sudo().search([("company_id", "in", companies.ids)])
        accounts = self.env["billo.pay.account"].sudo().with_context(active_test=False).search(
            [("company_id", "in", companies.ids)])
        Payment = self.env["billo.pay.payment"].sudo()
        problems = Payment.search([("company_id", "in", companies.ids), "|", ("state", "in", OPEN_STATES),
                                   ("needs_review", "=", True)], limit=50)
        branches = []
        for company in desks.company_id.sorted("name"):
            mine = accounts.filtered(lambda a, company=company: a.company_id == company)
            branches.append({
                "id": company.id, "name": company.name,
                "desks": len(desks.filtered(lambda d, company=company: d.company_id == company)),
                "accounts": {a.provider: a._info() for a in mine if a.provider in PROVIDERS},
            })
        return {
            "providers": self._providers(),
            "branches": branches,
            "problems": [p._info(date=fields.Datetime.to_string(p.create_date), desk=p.pos_config_id.name)
                         for p in problems],
        }

    @api.model
    def save_account(self, company_id, provider, vals):
        """Connect, change or switch off a provider of a branch.

        ``vals``: ``active``, ``environment``, ``demo_scenario``, ``values``
        (``{key: text}``; an empty secret keeps the saved one) and ``forget``
        (switch off and erase the saved keys).
        """
        self.env["billo.integrations"]._check_admin()
        company = self.env["res.company"].sudo().browse(int(company_id or 0)).exists()
        if not company or company not in self.env.user.company_ids:
            raise AccessError(self.env._("This branch is not available."))
        adapter = PROVIDERS.get(provider)
        if not adapter:
            raise ValidationError(self.env._("Unknown payment provider."))
        vals = vals or {}
        Account = self.env["billo.pay.account"].sudo().with_context(active_test=False)
        account = Account.search([("company_id", "=", company.id), ("provider", "=", provider)], limit=1)
        if vals.get("forget"):
            if account:
                account.write({"active": False, "settings": {}, "secrets": {}})
            return self.get_settings()
        settings = dict(account.settings or {})
        secrets = dict(account.secrets or {})
        given = vals.get("values") or {}
        for field in adapter.fields:
            if field["key"] not in given:
                continue
            value = str(given[field["key"]] or "").strip()[:300]
            if field.get("secret"):
                if value:  # empty: keep the saved secret
                    secrets[field["key"]] = value
            else:
                settings[field["key"]] = value
        environment = vals.get("environment") or account.environment or "demo"
        active = bool(vals.get("active", True))
        if active and environment != "demo":
            missing = [self._label(f["label"]) for f in adapter.fields
                       if f.get("required") and not (secrets if f.get("secret") else settings).get(f["key"])]
            if missing:
                raise ValidationError(self.env._("Fill in: %s", ", ".join(missing)))
        scenario = vals.get("demo_scenario") or account.demo_scenario or "approve"
        if scenario not in dict(Account._fields["demo_scenario"].selection):
            raise ValidationError(self.env._("Unknown DEMO answer."))
        values = {"company_id": company.id, "provider": provider, "active": active, "environment": environment,
                  "demo_scenario": scenario, "settings": settings, "secrets": secrets}
        if account:
            account.write(values)
        else:
            account = Account.create(values)
        if active:
            account._ensure_method()
        return self.get_settings()


class BilloIntegrations(models.AbstractModel):
    _inherit = "billo.integrations"

    @api.model
    def _cards(self):
        cards = super()._cards()
        companies = self.env.user.company_ids
        accounts = self.env["billo.pay.account"].sudo().search([("company_id", "in", companies.ids)])
        accounts = accounts.filtered(lambda a: a.provider in PROVIDERS)
        problems = self.env["billo.pay.payment"].sudo().search_count(
            [("company_id", "in", companies.ids), "|", ("state", "in", OPEN_STATES), ("needs_review", "=", True)])
        names = ", ".join(provider_label(code) for code in sorted(set(accounts.mapped("provider")), key=provider_order))
        demo = accounts.filtered(lambda a: a.environment == "demo")
        card = {"key": "online_pay", "title": self.env._("Click / Payme"), "icon": "wallet",
                "description": self.env._("The customer pays in the Click or Payme app; the cashier scans the payment code."),
                "dialog": "online_pay", "sequence": 40}
        if problems:
            card.update(status="error", status_label=self.env._("%s unfinished payment(s)", problems))
        elif accounts:
            card.update(status="warning" if demo else "on",
                        status_label=self.env._("Test (DEMO): %s", names) if demo else self.env._("Connected: %s", names))
        else:
            card.update(status="off", status_label=self.env._("Not connected"))
        if demo:
            card["note"] = self.env._("DEMO: no real money moves. The real connection needs the contract and a test with the provider.")
        return cards + [card]
