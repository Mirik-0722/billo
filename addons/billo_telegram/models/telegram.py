import logging
import re
from contextlib import contextmanager
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.modules import module as odoo_module
from odoo.tools import str2bool

from . import transport

_logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"^\d{5,12}:[A-Za-z0-9_-]{30,}$")
CHAT_RE = re.compile(r"^(-?\d{3,20}|@[A-Za-z0-9_]{5,32})$")
RETRY_MINUTES = [1, 5, 15, 60, 180]
TO_SEND = ("queued", "retry")


class BilloTelegramBot(models.Model):
    """Telegram bot of one company (branch)."""

    _name = "billo.telegram.bot"
    _description = "Billo Telegram bot of a company"

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade")
    active = fields.Boolean(default=True)
    token = fields.Char(groups="base.group_system", copy=False)
    chat_id = fields.Char("Chat")
    chat_title = fields.Char()
    lang = fields.Selection([("uz_UZ", "O‘zbekcha"), ("ru_RU", "Русский")], default="uz_UZ", required=True)
    notify_sales = fields.Boolean("Sales", default=True)
    notify_refunds = fields.Boolean("Returns", default=True)
    last_ok = fields.Datetime(readonly=True)
    last_error = fields.Char(readonly=True)

    _company_unique = models.UniqueIndex("(company_id) WHERE active", "A branch has one Telegram bot.")

    @api.constrains("chat_id")
    def _check_chat(self):
        for bot in self:
            if bot.chat_id and not CHAT_RE.match(bot.chat_id):
                raise ValidationError(self.env._("The chat is a number (for a group: -100…) or @channel_name."))

    def _token(self):
        return self.sudo().token or ""

    def _info(self):
        self.ensure_one()
        return {
            "id": self.id, "active": self.active, "has_token": bool(self._token()), "chat_id": self.chat_id or "",
            "chat_title": self.chat_title or "", "lang": self.lang, "notify_sales": self.notify_sales,
            "notify_refunds": self.notify_refunds, "last_error": self.last_error or "",
            "last_ok": fields.Datetime.to_string(self.last_ok) if self.last_ok else "",
        }


class BilloTelegramMessage(models.Model):
    """One message of the sending queue."""

    _name = "billo.telegram.message"
    _description = "Billo Telegram message"
    _order = "id desc"

    key = fields.Char(required=True, readonly=True)
    kind = fields.Selection([("sale", "Sale"), ("refund", "Return"), ("test", "Test message")], required=True, readonly=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True, ondelete="cascade")
    bot_id = fields.Many2one("billo.telegram.bot", required=True, readonly=True, ondelete="cascade")
    # indexed: deleting a draft order checks this column
    order_id = fields.Many2one("pos.order", readonly=True, ondelete="set null", index="btree_not_null")
    text = fields.Text(readonly=True)
    state = fields.Selection([
        ("queued", "Queued"), ("sending", "Sending"), ("sent", "Sent"), ("retry", "Waiting for a retry"),
        ("failed", "Not sent"), ("blocked", "Not sent: test database"),
    ], default="queued", required=True, readonly=True, index=True)
    attempts = fields.Integer(readonly=True)
    next_try = fields.Datetime(readonly=True, default=fields.Datetime.now)
    error = fields.Char(readonly=True)
    possible_duplicate = fields.Boolean(readonly=True, help="An answer was lost: Telegram may show it twice.")
    telegram_message_id = fields.Char(readonly=True)
    sent_at = fields.Datetime(readonly=True)

    _key_unique = models.UniqueIndex("(key)", "This message is already queued.")
    _company_state_idx = models.Index("(company_id, state)")

    def write(self, vals):
        if not self.env.context.get("billo_telegram_post"):
            raise UserError(self.env._("Queued messages cannot be changed."))
        return super().write(vals)

    def _post(self, vals):
        return self.with_context(billo_telegram_post=True).write(vals)

    # ---------------------------------------------------------------- text
    @api.model
    def _money(self, amount, lang):
        text = f"{abs(amount):,.0f}".replace(",", " ")
        return f"{text} {'сум' if lang == 'ru_RU' else 'so‘m'}"

    @api.model
    def _order_text(self, order, bot):
        env = self.with_context(lang=bot.lang).env
        _ = env._
        tz = order.company_id.partner_id.tz or self.env.user.tz or "Asia/Tashkent"
        when = fields.Datetime.context_timestamp(self.with_context(tz=tz), order.date_order)
        refund = order.amount_total < 0
        parts = {}
        for payment in order.payment_ids:
            method = payment.payment_method_id
            if getattr(method, "billo_is_bonus", False):
                label = _("Bonus")
            elif method.is_cash_count:
                label = _("Cash")
            elif self.env["billo.pos"]._is_card_method(method):
                label = _("Card")
            else:
                label = method.name
            parts[label] = parts.get(label, 0.0) + payment.amount
        payments = ", ".join(f"{label} {self._money(amount, bot.lang)}" for label, amount in parts.items() if round(amount))
        lines = [
            ("↩️ " + _("Return")) if refund else ("🛒 " + _("New sale")),
            f"{_('Branch')}: {order.company_id.name}",
            f"{_('Cash desk')}: {order.config_id.name}",
            f"{_('Order')}: {order.pos_reference or order.name}",
            f"{_('Time')}: {when.strftime('%d.%m.%Y %H:%M')}",
            f"{_('Amount')}: {'−' if refund else ''}{self._money(order.amount_total, bot.lang)}",
            f"{_('Payment')}: {payments or '—'}",
        ]
        return "\n".join(lines)

    # ---------------------------------------------------------------- queue
    @api.model
    def _enqueue_order(self, order):
        """Queue the message of a paid sale in the transaction of the sale."""
        bot = self.env["billo.telegram.bot"].sudo().search([("company_id", "=", order.company_id.id)], limit=1)
        refund = order.amount_total < 0
        if not bot or not bot.chat_id or not (bot.notify_refunds if refund else bot.notify_sales):
            return self.browse()
        key = f"{'refund' if refund else 'sale'}:{order.uuid}"
        existing = self.sudo().search([("key", "=", key)], limit=1)
        if existing:
            return existing
        return self.sudo().create({
            "key": key, "kind": "refund" if refund else "sale", "company_id": order.company_id.id,
            "bot_id": bot.id, "order_id": order.id, "text": self._order_text(order, bot),
        })

    @api.model
    def _blocked(self):
        """A neutralized (test) database never sends messages out."""
        if odoo_module.current_test:
            return False
        return str2bool(self.env["ir.config_parameter"].sudo().get_param("database.is_neutralized") or "0", False)

    @contextmanager
    def _own_transaction(self):
        if odoo_module.current_test:
            with self.env.cr.savepoint():
                yield self.env(su=True)
            return
        with self.env.registry.cursor() as cr:
            yield self.env(cr=cr, su=True)

    def _send(self):
        """Send each message: claim it (committed), call Telegram, store the answer."""
        for message_id in self.ids:
            with self._own_transaction() as env:
                env.cr.execute("SELECT id FROM billo_telegram_message WHERE id = %s AND state IN %s FOR UPDATE SKIP LOCKED",
                               [message_id, TO_SEND])
                if not env.cr.fetchone():
                    continue
                message = env["billo.telegram.message"].browse(message_id)
                if message._blocked():
                    message._post({"state": "blocked", "error": "test database: not sent", "next_try": False})
                    continue
                bot = message.bot_id
                token, chat_id, text, active = bot._token(), bot.chat_id, message.text, bot.active
                message._post({"state": "sending", "attempts": message.attempts + 1})
            result, error, permanent, lost = None, "", False, False
            if not token or not chat_id or not active:
                error, permanent = "the bot has no token or chat", True
            else:
                try:
                    result = transport.send_message(token, chat_id, text)
                except transport.TelegramTimeout as exc:
                    error, lost = str(exc), True
                except transport.TelegramError as exc:
                    error, permanent = str(exc), exc.permanent
            with self._own_transaction() as env:
                message = env["billo.telegram.message"].browse(message_id)
                message._store(result, error, permanent, lost)

    def _store(self, result, error, permanent, lost):
        bot = self.bot_id.sudo()
        if result is not None and not error:
            self._post({"state": "sent", "telegram_message_id": result, "sent_at": fields.Datetime.now(),
                        "error": False, "next_try": False})
            bot.write({"last_ok": fields.Datetime.now(), "last_error": False})
            return
        values = {"error": (error or "")[:200]}
        if lost:
            values["possible_duplicate"] = True
        if permanent or self.attempts >= len(RETRY_MINUTES):
            values.update(state="failed", next_try=False)
        else:
            values.update(state="retry",
                          next_try=fields.Datetime.now() + timedelta(minutes=RETRY_MINUTES[self.attempts - 1]))
        self._post(values)
        bot.write({"last_error": (error or "")[:200]})
        _logger.info("Telegram message %s not sent (%s): %s", self.id, values["state"], (error or "")[:200])

    @api.model
    def _cron_send_queue(self):
        # A message left in "sending" (worker stopped after the call) may have been delivered.
        stale = self.sudo().search([("state", "=", "sending"),
                                    ("write_date", "<", fields.Datetime.now() - timedelta(minutes=10))])
        stale._post({"state": "retry", "possible_duplicate": True, "next_try": fields.Datetime.now()})
        if stale and not odoo_module.current_test:
            self.env.cr.commit()
        self.sudo().search([("state", "in", TO_SEND), ("next_try", "<=", fields.Datetime.now())],
                           order="id", limit=100)._send()

    @api.model
    def _fresh_info(self, message_id):
        """State after the committed sending (the request still sees its own snapshot)."""
        with self._own_transaction() as env:
            return env["billo.telegram.message"].browse(message_id)._info()

    def _info(self):
        self.ensure_one()
        return {
            "id": self.id, "kind": self.kind, "state": self.state, "company": self.company_id.name,
            "order": self.order_id.pos_reference or self.order_id.name or "", "error": self.error or "",
            "attempts": self.attempts, "possible_duplicate": self.possible_duplicate,
            "date": fields.Datetime.to_string(self.create_date),
        }


class BilloTelegramSettings(models.AbstractModel):
    _name = "billo.telegram.settings"
    _description = "Billo Telegram settings API"

    @api.model
    def _company(self, company_id):
        self.env["billo.integrations"]._check_admin()
        company = self.env["res.company"].sudo().browse(int(company_id or 0)).exists()
        if not company or company not in self.env.user.company_ids:
            raise AccessError(self.env._("This branch is not available."))
        return company

    @api.model
    def _bot(self, company):
        return self.env["billo.telegram.bot"].sudo().search([("company_id", "=", company.id)], limit=1)

    @api.model
    def get_settings(self):
        self.env["billo.integrations"]._check_admin()
        companies = self.env.user.company_ids
        bots = self.env["billo.telegram.bot"].sudo().search([("company_id", "in", companies.ids)])
        Message = self.env["billo.telegram.message"].sudo()
        problems = Message.search([("company_id", "in", companies.ids),
                                   ("state", "in", ("failed", "retry", "blocked"))], limit=30)
        return {
            "test_database": Message._blocked(),
            "companies": [{
                "id": c.id, "name": c.name,
                "bot": bots.filtered(lambda b, c=c: b.company_id == c)[:1]._info() if bots.filtered(lambda b, c=c: b.company_id == c) else False,
            } for c in companies],
            "problems": [m._info() for m in problems],
            "counts": {s: Message.search_count([("company_id", "in", companies.ids), ("state", "=", s)])
                       for s in ("sent", "retry", "failed", "blocked")},
        }

    @api.model
    def save_bot(self, company_id, vals):
        company = self._company(company_id)
        vals = vals or {}
        bot = self._bot(company)
        if vals.get("remove"):
            bot.active = False
            return self.get_settings()
        values = {
            "company_id": company.id, "chat_id": (vals.get("chat_id") or "").strip() or False,
            "lang": vals.get("lang") if vals.get("lang") in ("uz_UZ", "ru_RU") else "uz_UZ",
            "notify_sales": bool(vals.get("notify_sales", True)), "notify_refunds": bool(vals.get("notify_refunds", True)),
            "active": True,
        }
        token = (vals.get("token") or "").strip()
        if token:
            if not TOKEN_RE.match(token):
                raise ValidationError(self.env._("This is not a bot token (it looks like 123456789:AA…)."))
            values["token"] = token
        if bot:
            if bot.chat_id != values["chat_id"]:
                values["chat_title"] = False
            bot.write(values)
        else:
            self.env["billo.telegram.bot"].sudo().create(values)
        return self.get_settings()

    @api.model
    def check_chat(self, company_id):
        """Ask Telegram whether the bot can see the chat."""
        company = self._company(company_id)
        bot = self._bot(company)
        if not bot or not bot._token() or not bot.chat_id:
            raise UserError(self.env._("Save the bot token and the chat first."))
        if self.env["billo.telegram.message"]._blocked():
            raise UserError(self.env._("This is a test database: nothing is sent to Telegram."))
        try:
            title = transport.get_chat(bot._token(), bot.chat_id)
        except (transport.TelegramTimeout, transport.TelegramError) as error:
            bot.last_error = str(error)[:200]
            raise UserError(self.env._("Telegram: %s", str(error)[:200])) from None
        bot.write({"chat_title": title[:100], "last_error": False})
        return {"title": title}

    @api.model
    def send_test(self, company_id):
        company = self._company(company_id)
        bot = self._bot(company)
        if not bot or not bot.chat_id:
            raise UserError(self.env._("Save the bot token and the chat first."))
        text = self.with_context(lang=bot.lang).env._("✅ Billo: test message of %s", company.name)
        Message = self.env["billo.telegram.message"]
        with Message._own_transaction() as env:
            message_id = env["billo.telegram.message"].create({
                "key": f"test:{company.id}:{fields.Datetime.now().isoformat()}:{self.env.uid}", "kind": "test",
                "company_id": company.id, "bot_id": bot.id, "text": text,
            }).id
        Message.browse(message_id)._send()
        return Message._fresh_info(message_id)

    @api.model
    def resend(self, message_id):
        self.env["billo.integrations"]._check_admin()
        message = self.env["billo.telegram.message"].sudo().browse(int(message_id or 0)).exists()
        if not message or message.company_id not in self.env.user.company_ids:
            raise UserError(self.env._("Message not found."))
        if message.state not in ("failed", "blocked", "retry"):
            raise UserError(self.env._("Only an unsent message can be sent again."))
        Message = self.env["billo.telegram.message"]
        with Message._own_transaction() as env:
            env["billo.telegram.message"].browse(message.id)._post(
                {"state": "queued", "attempts": 0, "next_try": fields.Datetime.now()})
        Message.browse(message.id)._send()
        return Message._fresh_info(message.id)


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _process_saved_order(self, draft):
        order_id = super()._process_saved_order(draft)
        if not draft and self.state in ("paid", "done", "invoiced"):
            try:
                with self.env.cr.savepoint():
                    self.env["billo.telegram.message"]._enqueue_order(self)
            except Exception:
                _logger.exception("Telegram message of order %s not queued", self.name)
        return order_id


class BilloIntegrations(models.AbstractModel):
    _inherit = "billo.integrations"

    @api.model
    def _cards(self):
        cards = super()._cards()
        companies = self.env.user.company_ids
        bots = self.env["billo.telegram.bot"].sudo().search([("company_id", "in", companies.ids), ("chat_id", "!=", False)])
        failed = self.env["billo.telegram.message"].sudo().search_count(
            [("company_id", "in", companies.ids), ("state", "=", "failed")])
        card = {"key": "telegram", "title": self.env._("Telegram bot"), "icon": "telegram",
                "description": self.env._("Order and sales notifications for the company."),
                "dialog": "telegram", "sequence": 30}
        if failed:
            card.update(status="error", status_label=self.env._("%s message(s) not sent", failed))
        elif bots:
            card.update(status="on", status_label=self.env._("Connected: %s", len(bots)))
        else:
            card.update(status="off", status_label=self.env._("Not connected"))
        if self.env["billo.telegram.message"]._blocked():
            card["note"] = self.env._("Test database: messages are kept in the queue, not sent.")
        return cards + [card]
