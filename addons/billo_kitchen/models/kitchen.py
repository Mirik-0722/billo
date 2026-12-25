import calendar
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

KITCHEN_STATES = [("new", "New"), ("cooking", "Cooking"), ("ready", "Ready"), ("served", "Handed over")]
ACTIVE_STATES = ("new", "cooking", "ready")
# What a tap may do: forward, or one step back after a wrong tap.
NEXT_STATES = {"new": ("cooking", "ready"), "cooking": ("ready", "new"), "ready": ("served", "cooking")}
BOARD_READY_MINUTES = 15  # a ready number leaves the customer board after this time
POLL_SECONDS = 4
SCREEN_KINDS = {"kitchen": "billo_kitchen_token", "board": "billo_board_token"}


class ResCompany(models.Model):
    _inherit = "res.company"

    # Secret links of the screens of the branch. Read only by the server.
    billo_kitchen_token = fields.Char("Kitchen screen key", copy=False, groups="base.group_system")
    billo_board_token = fields.Char("Order board key", copy=False, groups="base.group_system")


class PosOrder(models.Model):
    _inherit = "pos.order"

    billo_kitchen_state = fields.Selection(KITCHEN_STATES, "Kitchen status", copy=False, readonly=True)
    billo_kitchen_at = fields.Datetime("Kitchen status since", copy=False, readonly=True)

    _billo_kitchen_idx = models.Index("(company_id) WHERE billo_kitchen_state IN ('new', 'cooking', 'ready')")

    def _process_saved_order(self, draft):
        order_id = super()._process_saved_order(draft)
        if not draft:
            self._billo_kitchen_enter()
        return order_id

    def _billo_kitchen_enter(self):
        """A paid sale of a fast-food cash desk becomes a new kitchen ticket."""
        for order in self:
            if order.billo_kitchen_state or order.config_id.billo_mode != "food" or order.is_refund:
                continue
            if not order.lines.filtered(lambda l: l.qty > 0):
                continue
            order.write({"billo_kitchen_state": "new", "billo_kitchen_at": fields.Datetime.now()})
            self.env["billo.kitchen"]._desks_changed(order.company_id)


class PosSession(models.Model):
    _inherit = "pos.session"

    def write(self, vals):
        res = super().write(vals)
        if vals.get("state") == "closed":
            # the tickets of a closed day leave the screens
            self.env["billo.kitchen"]._desks_changed(self.company_id)
        return res


class BilloKitchen(models.AbstractModel):
    _name = "billo.kitchen"
    _description = "Billo kitchen screens"

    # ---------------------------------------------------------------- links (managers)
    @api.model
    def _food_companies(self, companies):
        configs = self.env["pos.config"].sudo().search(
            [("company_id", "in", companies.ids), ("billo_mode", "=", "food")])
        return configs.company_id

    @api.model
    def _screen_row(self, company):
        company = company.sudo()
        for field in SCREEN_KINDS.values():
            if not company[field]:
                company[field] = secrets.token_urlsafe(24)
        lang = self.env.lang or "uz_UZ"
        return {
            "company_id": company.id, "company": company.name,
            "kitchen_path": f"/billo/kitchen/{company.billo_kitchen_token}?lang={lang}",
            "board_path": f"/billo/board/{company.billo_board_token}?lang={lang}",
        }

    @api.model
    def get_screens(self):
        """Links of the kitchen screen and of the order board, per fast-food branch."""
        companies = self.env["billo.pos"]._check_manager()
        return [self._screen_row(company) for company in self._food_companies(companies)]

    @api.model
    def reset_links(self, company_id):
        """Replace the links of a branch: the old ones stop working at once."""
        companies = self.env["billo.pos"]._check_manager()
        company = self._food_companies(companies).filtered(lambda c: c.id == int(company_id or 0))
        if not company:
            raise AccessError(self.env._("This branch has no fast-food cash desk."))
        company.sudo().write({field: False for field in SCREEN_KINDS.values()})
        return self._screen_row(company)

    # ---------------------------------------------------------------- screens (by the secret link)
    @api.model
    def _company_by_token(self, kind, token):
        field = SCREEN_KINDS.get(kind)
        if not field or not token or len(token) < 20:
            return self.env["res.company"]
        return self.env["res.company"].sudo().search([(field, "=", token)], limit=1)

    @api.model
    def _orders(self, company):
        """Tickets of the days that are open now, oldest first."""
        return self.env["pos.order"].sudo().search([
            ("company_id", "=", company.id), ("billo_kitchen_state", "in", ACTIVE_STATES),
            ("session_id.state", "!=", "closed")], order="date_order, id")

    @api.model
    def _number(self, order):
        return str(order.tracking_number or order.id)[-3:].zfill(3)

    @api.model
    def _epoch(self, moment):
        return calendar.timegm(moment.timetuple()) if moment else 0

    @api.model
    def _kitchen_data(self, company):
        orders = []
        for order in self._orders(company):
            orders.append({
                "id": order.id, "number": self._number(order), "state": order.billo_kitchen_state,
                "type": order.billo_order_type or "", "desk": order.config_id.name,
                "created": self._epoch(order.date_order), "since": self._epoch(order.billo_kitchen_at),
                "note": order.general_customer_note or "",
                "lines": [{
                    "qty": int(line.qty) if line.qty == int(line.qty) else line.qty,
                    "name": line.full_product_name or line.product_id.display_name,
                    "note": line.customer_note or line.note or "",
                } for line in order.lines if line.qty > 0],
            })
        return {"now": self._epoch(fields.Datetime.now()), "orders": orders}

    @api.model
    def _board_data(self, company):
        fresh = fields.Datetime.now() - timedelta(minutes=BOARD_READY_MINUTES)
        cooking, ready = [], []
        for order in self._orders(company):
            if order.billo_kitchen_state != "ready":
                cooking.append(self._number(order))
            elif not order.billo_kitchen_at or order.billo_kitchen_at >= fresh:
                ready.append(self._number(order))
        return {"cooking": cooking, "ready": ready[::-1]}

    @api.model
    def _set_state(self, company, order_id, state):
        order = self.env["pos.order"].sudo().search([
            ("id", "=", int(order_id or 0)), ("company_id", "=", company.id),
            ("billo_kitchen_state", "in", ACTIVE_STATES)])
        if not order:
            raise ValidationError(self.env._("This order is no longer in the kitchen."))
        if state not in NEXT_STATES[order.billo_kitchen_state]:
            raise ValidationError(self.env._("The order has already been moved: the screen is refreshed."))
        order.write({"billo_kitchen_state": state, "billo_kitchen_at": fields.Datetime.now()})
        self._desks_changed(company)
        return self._kitchen_data(company)

    @api.model
    def _labels(self, kind):
        _ = self.env._
        if kind == "board":
            return {"title": _("Orders"), "cooking": _("Being prepared"), "ready": _("Ready"),
                    "empty_ready": _("Your number appears here when the order is ready"),
                    "offline": _("No connection. Trying again…")}
        return {
            "title": _("Kitchen"), "new": _("New orders"), "cooking": _("Cooking"), "ready": _("Ready"),
            "start": _("Start"), "done": _("Ready"), "served": _("Handed over"), "back": _("Back"),
            "here": _("Here"), "takeaway": _("Take away"), "empty": _("No orders"),
            "offline": _("No connection. Trying again…"), "sound": _("Sound"),
            "min": _("min"),
        }


class BilloKitchenDesk(models.AbstractModel):
    """Orders of the kitchen on the cash desk: the cashier sees what is being
    prepared and what is ready, and marks an order as handed over."""

    _inherit = "billo.kitchen"

    @api.model
    def _desk_company(self, config_id):
        config = self.env["billo.pos"]._check_desk(config_id)
        if config.billo_mode != "food":
            raise AccessError(self.env._("This cash desk is not a fast-food cash desk."))
        return config.company_id

    @api.model
    def _desk_counts(self, company):
        states = self._orders(company).mapped("billo_kitchen_state")
        return {"ready": states.count("ready"), "active": len(states)}

    @api.model
    def _desks_changed(self, companies):
        """Tell the open fast-food cash desks of ``companies`` that the kitchen
        orders changed: once per transaction, with the counters after it."""
        pending = self.env.cr.precommit.data.setdefault("billo.kitchen.desks", set())
        if not pending:
            self.env.cr.precommit.add(self._desks_flush)
        pending.update(companies.ids)

    @api.model
    def _desks_flush(self):
        ids = self.env.cr.precommit.data.pop("billo.kitchen.desks", set())
        for company in self.env["res.company"].sudo().browse(sorted(ids)).exists():
            desks = self.env["pos.session"].sudo().search([
                ("company_id", "=", company.id), ("state", "!=", "closed"),
                ("config_id.billo_mode", "=", "food")]).config_id
            if desks:
                # Counters only: the list is loaded by the cash desk's own, checked call.
                counts = self._desk_counts(company)
                for desk in desks:
                    desk._notify("BILLO_KITCHEN", counts)

    @api.model
    def get_desk_orders(self, config_id, brief=False):
        """Active orders of the branch for the cash desk ``config_id``.

        ``brief`` gives only the counters: the cash screen asks for them when
        it opens and when live messages may have been missed.
        """
        company = self._desk_company(config_id)
        if brief:
            return self._desk_counts(company)
        return dict(self._kitchen_data(company), **self._desk_counts(company))

    @api.model
    def set_desk_state(self, config_id, order_id, state):
        """The cashier moves an order forward only: to "ready" or to "handed over"."""
        company = self._desk_company(config_id)
        if state not in ("ready", "served"):
            raise ValidationError(self.env._("The cash desk can only mark an order as ready or handed over."))
        self._set_state(company, order_id, state)
        return self.get_desk_orders(config_id)
