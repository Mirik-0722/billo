from odoo import api, fields, models

OPEN_STATES = ("opening_control", "opened", "closing_control")


class BilloLive(models.AbstractModel):
    """Open cash desks hear about stock and product changes at once."""

    _inherit = "billo.live"

    @api.model
    def _billo_live_desk(self, configs, stock=False, product_ids=()):
        pending = self.env.cr.precommit.data.setdefault("billo.live.desks", {})
        if not pending:
            self.env.cr.precommit.add(self._billo_live_desk_flush)
        for config in configs:
            entry = pending.setdefault(config.id, {"stock": False, "products": set()})
            entry["stock"] = entry["stock"] or bool(stock)
            entry["products"].update(product_ids)

    @api.model
    def _billo_live_desk_flush(self):
        pending = self.env.cr.precommit.data.pop("billo.live.desks", {})
        for config in self.env["pos.config"].sudo().browse(list(pending)).exists():
            entry = pending[config.id]
            # Only ids: the cash desk loads the products through its own calls.
            config._notify("BILLO_LIVE", {"stock": entry["stock"], "products": sorted(entry["products"])[:200],
                                          "all_products": len(entry["products"]) > 200})

    @api.model
    def _billo_open_desks(self, domain):
        return self.env["pos.session"].sudo().search(
            [("state", "in", OPEN_STATES)] + domain).config_id

    @api.model
    def _billo_products_changed(self, templates):
        super()._billo_products_changed(templates)
        if not templates:
            return
        domain = [("company_id", "in", templates.company_id.ids)] if all(t.company_id for t in templates) else []
        self._billo_live_desk(self._billo_open_desks(domain), product_ids=templates.ids)

    @api.model
    def _billo_stock_changed(self, warehouses, companies):
        super()._billo_stock_changed(warehouses, companies)
        if warehouses:
            desks = self._billo_open_desks([("config_id.picking_type_id.warehouse_id", "in", warehouses.ids)])
            self._billo_live_desk(desks, stock=True)

    @api.model
    def pos_changes(self, config_id, since):
        """Products changed since ``since`` (server time, as returned in
        ``now``): the fallback of a cash desk that missed live messages
        (network cut, no websocket)."""
        self.env["billo.pos"]._check_desk(config_id)
        now = fields.Datetime.now()
        res = {"now": fields.Datetime.to_string(now), "products": [], "all_products": False}
        try:
            since = fields.Datetime.to_datetime(since)
        except (TypeError, ValueError):
            since = None
        if not since:
            return res
        Template = self.env["product.template"].sudo().with_context(active_test=False)
        variants = self.env["product.product"].sudo().with_context(active_test=False).search(
            [("write_date", ">=", since)], limit=201)
        ids = set(Template.search([("write_date", ">=", since)], limit=201).ids) | set(variants.product_tmpl_id.ids)
        res.update(products=sorted(ids)[:200], all_products=len(ids) > 200)
        return res


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _process_saved_order(self, draft):
        order_id = super()._process_saved_order(draft)
        if not draft:
            self.env["billo.live"]._billo_live("sales", self.company_id)
        return order_id


class PosSession(models.Model):
    _inherit = "pos.session"

    @api.model_create_multi
    def create(self, vals_list):
        sessions = super().create(vals_list)
        self.env["billo.live"]._billo_live("shifts", sessions.company_id)
        return sessions

    def write(self, vals):
        res = super().write(vals)
        if "state" in vals:
            self.env["billo.live"]._billo_live("shifts", self.company_id)
        return res
