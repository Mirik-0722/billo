from odoo import api, models

LIVE_SUBCHANNEL = "billo.live"


class BilloLive(models.AbstractModel):
    """Live updates of the Billo screens.

    When something changes (a sale, a stock movement, a product, a shift) the
    server announces *what* changed on the Odoo bus, once per transaction and
    per branch. The message carries no business data: every screen reloads
    through its usual, access-checked calls.
    """

    _name = "billo.live"
    _description = "Billo live updates"

    @api.model
    def _billo_live(self, topic, companies):
        """Announce ``topic`` ("sales", "stock", "products", "shifts") to the
        back-office screens of ``companies`` when the transaction commits."""
        pending = self.env.cr.precommit.data.setdefault("billo.live", {})
        if not pending:
            self.env.cr.precommit.add(self._billo_live_flush)
        for company in companies:
            pending.setdefault(company.id, set()).add(topic)

    @api.model
    def _billo_live_flush(self):
        pending = self.env.cr.precommit.data.pop("billo.live", {})
        Bus = self.env["bus.bus"].sudo()
        for company in self.env["res.company"].sudo().browse(list(pending)).exists():
            Bus._sendone((company, LIVE_SUBCHANNEL), "billo.live", {
                "company_id": company.id,
                "topics": sorted(pending[company.id]),
            })

    @api.model
    def _billo_products_changed(self, templates):
        """Products were created or changed (hook: cash desks add theirs)."""
        if templates:
            companies = templates.company_id or self.env["res.company"].sudo().search([])
            self._billo_live("products", companies)

    @api.model
    def _billo_stock_changed(self, warehouses, companies):
        """Stock moved in ``warehouses`` (hook: cash desks add theirs)."""
        self._billo_live("stock", companies)


class IrWebsocket(models.AbstractModel):
    _inherit = "ir.websocket"

    def _build_bus_channel_list(self, channels):
        channels = super()._build_bus_channel_list(channels)
        user = self.env.user
        if user and user._is_internal() and user.has_group("billo_core.group_billo_user"):
            # One private channel per branch the employee may work in.
            channels.extend((company, LIVE_SUBCHANNEL) for company in user.company_ids)
        return channels
