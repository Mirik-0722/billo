import json
import logging
import re
from contextlib import contextmanager
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.modules import module as odoo_module

from .adapters import ADAPTERS, FiscalTimeout

_logger = logging.getLogger(__name__)

MXIK_RE = re.compile(r"^\d{17}$")
PACKAGE_RE = re.compile(r"^\d{1,20}$")
RETRY_MINUTES = [1, 5, 15, 60, 180]
OPEN_STATES = ("queued", "unknown", "error")


class BilloFiscalConfig(models.Model):
    """Fiscal setting of one company (STIR)."""

    _name = "billo.fiscal.config"
    _description = "Billo fiscal setting of a company"

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade")
    active = fields.Boolean(default=True)
    provider = fields.Selection([("demo", "DEMO (test environment only)")], required=True, default="demo")
    tin = fields.Char("STIR", required=True)
    device_id = fields.Char("Fiscal module")
    secret = fields.Char("Secret key", groups="base.group_system", copy=False)
    test_mode = fields.Boolean("Test environment", default=True)
    certified = fields.Boolean("Official approval received")
    device_tested = fields.Boolean("Tested with the real device")
    responsible_id = fields.Many2one("res.users", "Responsible", ondelete="set null")
    pos_config_ids = fields.Many2many("pos.config", string="Cash desks",
                                      help="Empty: every cash desk of the branch.")
    demo_scenario = fields.Selection([
        ("ok", "Registered"), ("timeout_registered", "No answer, but registered"),
        ("timeout_lost", "No answer, not registered"), ("reject", "Refused"),
    ], default="ok", required=True)

    _company_unique = models.UniqueIndex("(company_id) WHERE active", "A branch has one fiscal setting.")

    @api.constrains("tin")
    def _check_tin(self):
        for config in self:
            if not re.fullmatch(r"\d{9}|\d{14}", config.tin or ""):
                raise ValidationError(self.env._("The STIR has 9 digits (PINFL: 14)."))

    @api.constrains("provider", "test_mode", "certified", "device_tested")
    def _check_production(self):
        for config in self:
            adapter = ADAPTERS.get(config.provider)
            if config.test_mode:
                continue
            if adapter and adapter.test_only:
                raise ValidationError(self.env._("The DEMO provider works in the test environment only."))
            if not (config.certified and config.device_tested):
                raise ValidationError(self.env._(
                    "Production needs the official approval and a test with the real device."))

    @api.constrains("company_id", "pos_config_ids")
    def _check_desks(self):
        for config in self:
            if config.pos_config_ids.filtered(lambda d: d.company_id != config.company_id):
                raise ValidationError(self.env._("Only the cash desks of this branch can be chosen."))

    def _adapter(self):
        self.ensure_one()
        adapter = ADAPTERS.get(self.provider)
        if not adapter:
            raise UserError(self.env._("The fiscal provider is not available."))
        return adapter(self)

    @api.model
    def _for_order(self, order):
        config = self.sudo().search([("company_id", "=", order.company_id.id)], limit=1)
        if config and (not config.pos_config_ids or order.config_id in config.pos_config_ids):
            return config
        return self.browse()

    def _info(self):
        self.ensure_one()
        return {
            "id": self.id, "provider": self.provider, "tin": self.tin, "device_id": self.device_id or "",
            "test_mode": self.test_mode, "certified": self.certified, "device_tested": self.device_tested,
            "responsible_id": self.responsible_id.id or False, "responsible": self.responsible_id.name or "",
            "pos_config_ids": self.pos_config_ids.ids, "demo_scenario": self.demo_scenario,
            "has_secret": bool(self.sudo().secret),
        }


class BilloFiscalDocument(models.Model):
    """Fiscal document of one sale or return."""

    _name = "billo.fiscal.document"
    _description = "Billo fiscal document"
    _order = "id desc"

    op_id = fields.Char("Operation ID", required=True, readonly=True)
    kind = fields.Selection([("sale", "Sale"), ("refund", "Return")], required=True, readonly=True)
    order_id = fields.Many2one("pos.order", readonly=True, ondelete="restrict", index=True)
    order_uuid = fields.Char(readonly=True, index=True)
    origin_id = fields.Many2one("billo.fiscal.document", "Document of the sale", readonly=True, ondelete="restrict")
    company_id = fields.Many2one("res.company", required=True, readonly=True, ondelete="restrict")
    config_id = fields.Many2one("billo.fiscal.config", required=True, readonly=True, ondelete="restrict")
    pos_config_id = fields.Many2one("pos.config", "Cash desk", readonly=True, ondelete="set null")
    tin = fields.Char("STIR", readonly=True)
    amount_total = fields.Float(readonly=True)
    payload = fields.Text(readonly=True)
    state = fields.Selection([
        ("queued", "Queued"), ("unknown", "Answer lost"), ("error", "Waiting for a retry"),
        ("registered", "Registered"), ("failed", "Needs attention"),
    ], required=True, default="queued", readonly=True, index=True)
    attempts = fields.Integer(readonly=True)
    next_try = fields.Datetime(readonly=True)
    error = fields.Char(readonly=True)
    fiscal_sign = fields.Char(readonly=True)
    receipt_no = fields.Char(readonly=True)
    terminal_id = fields.Char("Fiscal module", readonly=True)
    qr_url = fields.Char("QR", readonly=True)
    test = fields.Boolean(readonly=True)
    registered_at = fields.Datetime(readonly=True)
    log = fields.Text(readonly=True)

    _op_unique = models.UniqueIndex("(op_id)", "This sale already has a fiscal document.")
    _company_state_idx = models.Index("(company_id, state)")

    def write(self, vals):
        if not self.env.context.get("billo_fiscal_post"):
            raise UserError(self.env._("Fiscal documents cannot be changed."))
        return super().write(vals)

    def unlink(self):
        raise UserError(self.env._("Fiscal documents cannot be deleted."))

    def _post(self, vals, note=""):
        if note:
            line = f"{fields.Datetime.now()} {note}"[:300]
            vals["log"] = ((self.log + "\n") if self.log else "") + line
        self.with_context(billo_fiscal_post=True).write(vals)

    # ---------------------------------------------------------------- payload
    @api.model
    def _payload(self, order, origin=None):
        """Lines, payments and totals in the provider scheme; raises on wrong data."""
        problems, items = [], []
        sign = -1 if order.amount_total < 0 else 1
        for line in order.lines.filtered(lambda l: not l.combo_parent_id):
            tmpl = line.product_id.product_tmpl_id
            mxik = (tmpl.billo_mxik_code or "").strip()
            package = (tmpl.billo_package_code or "").strip()
            if not MXIK_RE.match(mxik):
                problems.append(self.env._("%s: MXIK must have 17 digits", line.product_id.display_name))
            if not PACKAGE_RE.match(package):
                problems.append(self.env._("%s: package code is missing", line.product_id.display_name))
            gross = abs(line.price_unit * line.qty)
            total = abs(line.price_subtotal_incl)
            taxes = line.tax_ids
            items.append({
                "name": line.full_product_name or line.product_id.display_name,
                "mxik": mxik, "package_code": package, "barcode": line.product_id.barcode or "",
                "qty": abs(line.qty), "unit": line.product_id.uom_id.name,
                "price": round(line.price_unit, 2), "discount": round(max(gross - total, 0.0), 2),
                "vat_percent": sum(t.amount for t in taxes if t.amount_type == "percent"),
                "vat": round(abs(line.price_subtotal_incl - line.price_subtotal), 2),
                "total": round(total, 2),
            })
        if not items:
            problems.append(self.env._("The receipt has no lines."))
        cash = card = bonus = other = 0.0
        for payment in order.payment_ids:
            method = payment.payment_method_id
            amount = payment.amount * sign  # the change is a negative cash line
            if getattr(method, "billo_is_bonus", False):
                bonus += amount
            elif method.is_cash_count:
                cash += amount
            elif self.env["billo.pos"]._is_card_method(method):
                card += amount
            else:
                other += amount
        total = round(abs(order.amount_total), 2)
        if abs(sum(i["total"] for i in items) - total) > 0.01:
            problems.append(self.env._("The lines do not add up to the total of the sale."))
        if abs(cash + card + bonus + other - total) > 0.01:
            problems.append(self.env._("The payments do not add up to the total of the sale."))
        if problems:
            raise ValidationError("; ".join(problems))
        data = {
            "kind": "refund" if sign < 0 else "sale", "tin": None, "order": order.pos_reference or order.name,
            "time": fields.Datetime.to_string(order.date_order), "items": items, "total": total,
            "payments": {"cash": round(cash, 2), "card": round(card, 2), "bonus": round(bonus, 2), "other": round(other, 2)},
        }
        if origin:
            data["origin"] = {"fiscal_sign": origin.fiscal_sign, "receipt_no": origin.receipt_no,
                              "terminal_id": origin.terminal_id, "time": fields.Datetime.to_string(origin.registered_at)}
        return data

    # ---------------------------------------------------------------- queue
    @api.model
    def _enqueue(self, order):
        """Queue the fiscal document of a paid sale (same transaction as the sale)."""
        config = self.env["billo.fiscal.config"]._for_order(order)
        if not config:
            return self.browse()
        kind = "refund" if order.amount_total < 0 else "sale"
        op_id = f"{kind}:{order.uuid}"
        existing = self.sudo().search([("op_id", "=", op_id)], limit=1)
        if existing:
            return existing
        origin = self.browse()
        if kind == "refund":
            sale = order.lines.refunded_orderline_id.order_id[:1]
            origin = self.sudo().search([("order_id", "=", sale.id), ("kind", "=", "sale")], limit=1) if sale else origin
        doc = self.sudo().create({
            "op_id": op_id, "kind": kind, "order_id": order.id, "order_uuid": order.uuid,
            "origin_id": origin.id, "company_id": order.company_id.id, "config_id": config.id,
            "pos_config_id": order.config_id.id, "tin": config.tin, "amount_total": order.amount_total,
            "next_try": fields.Datetime.now(),
        })
        if not odoo_module.current_test:
            ids = [doc.id]
            dbname = self.env.cr.dbname

            def send_after_commit():
                try:
                    from odoo.modules.registry import Registry
                    with Registry(dbname).cursor() as cr:
                        env = api.Environment(cr, api.SUPERUSER_ID, {})
                        env["billo.fiscal.document"].browse(ids)._process()
                except Exception:
                    _logger.exception("Fiscal sending postponed for %s", ids)

            self.env.cr.postcommit.add(send_after_commit)
        return doc

    @contextmanager
    def _own_transaction(self):
        if odoo_module.current_test:
            with self.env.cr.savepoint():
                yield self.env(su=True)
            return
        with self.env.registry.cursor() as cr:
            yield self.env(cr=cr, su=True)

    def _process(self):
        """Send (or ask the status of) each document, one committed transaction each."""
        for doc_id in self.ids:
            with self._own_transaction() as env:
                env.cr.execute("SELECT id FROM billo_fiscal_document WHERE id = %s AND state IN %s FOR UPDATE SKIP LOCKED",
                               [doc_id, OPEN_STATES])
                if not env.cr.fetchone():
                    continue  # done, or another worker has it
                env["billo.fiscal.document"].browse(doc_id)._process_one()

    def _retry_later(self, error, permanent=False):
        attempts = self.attempts + 1
        if permanent or attempts >= len(RETRY_MINUTES):
            self._post({"state": "failed", "attempts": attempts, "error": error[:200], "next_try": False},
                       f"needs attention: {error}")
            _logger.warning("Fiscal document %s needs attention: %s", self.op_id, error)
            return
        self._post({"state": "error", "attempts": attempts, "error": error[:200],
                    "next_try": fields.Datetime.now() + timedelta(minutes=RETRY_MINUTES[attempts - 1])},
                   f"retry later: {error}")

    def _store(self, result, note):
        self._post({
            "state": "registered", "fiscal_sign": result.get("fiscal_sign"), "receipt_no": result.get("receipt_no"),
            "terminal_id": result.get("terminal_id"), "qr_url": result.get("qr_url") or False,
            "test": bool(result.get("test")), "registered_at": fields.Datetime.now(), "error": False, "next_try": False,
        }, note)

    def _process_one(self):
        self.ensure_one()
        adapter = self.config_id._adapter()
        try:
            if self.state == "unknown":
                # The last answer was lost: never send again before the status is known.
                status = adapter.status(self)
                if status.get("state") == "registered":
                    self._store(status, "registered (found by the status query)")
                    return
                self._post({}, "status: not registered, sending again")
            if self.kind == "refund":
                origin = self.origin_id
                if not origin or origin.state != "registered":
                    self._retry_later(self.env._("The fiscal document of the sale is not registered yet."))
                    return
            order = self.order_id
            try:
                data = self._payload(order, self.origin_id if self.kind == "refund" else None)
            except ValidationError as error:
                self._retry_later(str(error.args[0] if error.args else error), permanent=True)
                return
            data["tin"] = self.tin
            self._post({"payload": json.dumps(data, ensure_ascii=False)})
            result = adapter.register(self)
        except FiscalTimeout as error:
            self._post({"state": "unknown", "attempts": self.attempts + 1,
                        "next_try": fields.Datetime.now() + timedelta(minutes=1), "error": str(error)[:200]},
                       "answer lost")
            return
        except Exception as error:
            _logger.exception("Fiscal provider error for %s", self.op_id)
            self._retry_later(f"provider error: {type(error).__name__}")
            return
        if result.get("state") == "registered":
            self._store(result, "registered")
        else:
            self._retry_later(result.get("message") or "refused", permanent=True)

    @api.model
    def _cron_process_queue(self):
        docs = self.sudo().search([("state", "in", OPEN_STATES), ("next_try", "<=", fields.Datetime.now())],
                                  order="id", limit=200)
        docs._process()

    # ---------------------------------------------------------------- cash desk
    def _receipt(self):
        """Fiscal block of the cash desk receipt."""
        self.ensure_one()
        _ = self.env._
        if self.state != "registered":
            return {"state": self.state, "qr": "", "fields": [
                {"label": _("Fiscal receipt"), "value": _("being registered") if self.state != "failed" else _("delayed")}]}
        rows = [{"label": _("Fiscal sign"), "value": self.fiscal_sign},
                {"label": _("Receipt No."), "value": self.receipt_no},
                {"label": _("Fiscal module"), "value": self.terminal_id},
                {"label": _("STIR"), "value": self.tin}]
        if self.test:
            rows.append({"label": _("TEST"), "value": _("not a valid fiscal receipt")})
        return {"state": "registered", "qr": self.qr_url or "", "test": self.test, "fields": rows}

    @api.model
    def pos_status(self, order_uuids):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_cashier"):
            raise AccessError(self.env._("You are not allowed to see fiscal receipts."))
        docs = self.sudo().search([("order_uuid", "in", list(order_uuids or [])[:50]),
                                   ("company_id", "in", self.env.user.company_ids.ids)])
        return {d.order_uuid: d._receipt() for d in docs}

    # ---------------------------------------------------------------- manager actions
    def _check_manager(self):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_branch_manager"):
            raise AccessError(self.env._("Only a manager handles fiscal problems."))

    @api.model
    def retry(self, doc_id):
        """Send a stopped document again (after the product data is fixed)."""
        self._check_manager()
        doc = self.sudo().browse(int(doc_id or 0)).exists()
        if not doc or doc.company_id not in self.env.user.company_ids:
            raise UserError(self.env._("Fiscal document not found."))
        if doc.state != "failed":
            raise UserError(self.env._("Only a stopped document can be sent again."))
        # The status is asked first if an answer was ever lost.
        lost = "answer lost" in (doc.log or "")
        with self._own_transaction() as env:
            env["billo.fiscal.document"].browse(doc.id)._post(
                {"state": "unknown" if lost else "queued", "attempts": 0, "error": False,
                 "next_try": fields.Datetime.now()}, f"sent again by {self.env.user.name}")
        doc._process()
        with self._own_transaction() as env:
            return env["billo.fiscal.document"].browse(doc.id)._info()

    def _info(self):
        self.ensure_one()
        return {
            "id": self.id, "op_id": self.op_id, "kind": self.kind, "state": self.state, "amount": self.amount_total,
            "order": self.order_id.pos_reference or self.order_id.name or "", "desk": self.pos_config_id.name or "",
            "company": self.company_id.name, "error": self.error or "", "fiscal_sign": self.fiscal_sign or "",
            "date": fields.Datetime.to_string(self.create_date), "attempts": self.attempts,
        }

    @api.model
    def shift_summary(self, session):
        docs = self.sudo().search([("order_id", "in", session.order_ids.ids)])
        registered = docs.filtered(lambda d: d.state == "registered")
        return {
            "pos": round(sum(session.order_ids.filtered(lambda o: o.state in ("paid", "done", "invoiced")).mapped("amount_total")), 2),
            "fiscal": round(sum(registered.mapped("amount_total")), 2),
            "waiting": len(docs.filtered(lambda d: d.state in OPEN_STATES)),
            "failed": len(docs.filtered(lambda d: d.state == "failed")),
            "configured": bool(self.env["billo.fiscal.config"].sudo().search_count([("company_id", "=", session.company_id.id)])),
        }


class BilloFiscalSettings(models.AbstractModel):
    _name = "billo.fiscal.settings"
    _description = "Billo fiscal settings API"

    @api.model
    def get_settings(self):
        self.env["billo.integrations"]._check_admin()
        companies = self.env.user.company_ids
        configs = self.env["billo.fiscal.config"].sudo().search([("company_id", "in", companies.ids)])
        Doc = self.env["billo.fiscal.document"].sudo()
        Template = self.env["product.template"].sudo()
        problems = Doc.search([("company_id", "in", companies.ids), ("state", "in", ("failed",) + OPEN_STATES)], limit=50)
        missing = Template.search_count([("available_in_pos", "=", True), "|", "|",
                                         ("billo_mxik_code", "=", False), ("billo_package_code", "=", False),
                                         ("billo_mxik_code", "not =like", "_________________")])
        users = self.env["res.users"].sudo().search([("share", "=", False), ("company_ids", "in", companies.ids),
                                                     ("group_ids", "in", self.env.ref("billo_core.group_billo_branch_manager").ids)])
        return {
            "companies": [{
                "id": c.id, "name": c.name, "vat": c.vat or "",
                "config": (configs.filtered(lambda x, c=c: x.company_id == c)[:1]._info()
                           if configs.filtered(lambda x, c=c: x.company_id == c) else False),
                "desks": [{"id": d.id, "name": d.name} for d in self.env["pos.config"].sudo().search([("company_id", "=", c.id)])],
            } for c in companies],
            "users": [{"id": u.id, "name": u.name} for u in users],
            "problems": [d._info() for d in problems],
            "missing_mxik": missing,
            "counts": {
                "registered": Doc.search_count([("company_id", "in", companies.ids), ("state", "=", "registered")]),
                "waiting": Doc.search_count([("company_id", "in", companies.ids), ("state", "in", OPEN_STATES)]),
                "failed": Doc.search_count([("company_id", "in", companies.ids), ("state", "=", "failed")]),
            },
        }

    @api.model
    def save_config(self, company_id, vals):
        self.env["billo.integrations"]._check_admin()
        company = self.env["res.company"].sudo().browse(int(company_id or 0)).exists()
        if not company or company not in self.env.user.company_ids:
            raise AccessError(self.env._("This branch is not available."))
        vals = vals or {}
        Config = self.env["billo.fiscal.config"].sudo()
        config = Config.search([("company_id", "=", company.id)], limit=1)
        if vals.get("remove"):
            config.active = False
            return self.get_settings()
        desks = self.env["pos.config"].sudo().browse([int(i) for i in vals.get("pos_config_ids") or []]).exists()
        values = {
            "company_id": company.id, "provider": vals.get("provider") or "demo",
            "tin": re.sub(r"\D", "", vals.get("tin") or company.vat or ""),
            "device_id": (vals.get("device_id") or "")[:40], "test_mode": bool(vals.get("test_mode", True)),
            "certified": bool(vals.get("certified")), "device_tested": bool(vals.get("device_tested")),
            "responsible_id": int(vals.get("responsible_id") or 0) or False,
            "pos_config_ids": [(6, 0, desks.ids)], "demo_scenario": vals.get("demo_scenario") or "ok",
        }
        if vals.get("secret"):
            values["secret"] = str(vals["secret"])[:200]
        if config:
            config.write(values)
        else:
            Config.create(values)
        return self.get_settings()


class BilloIntegrations(models.AbstractModel):
    _inherit = "billo.integrations"

    @api.model
    def _cards(self):
        cards = super()._cards()
        companies = self.env.user.company_ids
        configs = self.env["billo.fiscal.config"].sudo().search([("company_id", "in", companies.ids)])
        failed = self.env["billo.fiscal.document"].sudo().search_count(
            [("company_id", "in", companies.ids), ("state", "=", "failed")])
        card = {"key": "fiscal", "title": self.env._("Tax and fiscalization"), "icon": "receipt",
                "description": self.env._("MXIK, fiscal receipt, QR code and the tax operator."),
                "dialog": "fiscal", "sequence": 10}
        if failed:
            card.update(status="error", status_label=self.env._("%s receipt(s) need attention", failed))
        elif configs:
            test = any(c.test_mode for c in configs)
            card.update(status="warning" if test else "on",
                        status_label=self.env._("Test (DEMO)") if test else self.env._("Connected: %s", len(configs)))
        else:
            card.update(status="off", status_label=self.env._("Not connected"))
        if any(c.provider == "demo" for c in configs):
            card["note"] = self.env._("The fiscal provider is not contracted: receipts are TEST, not fiscal.")
        return cards + [card]
