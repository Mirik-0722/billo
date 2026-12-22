from odoo import api, models
from odoo.exceptions import AccessError


class BilloIntegrations(models.AbstractModel):
    """Server side of the “Integrations” page."""

    _name = "billo.integrations"
    _description = "Billo integrations"

    @api.model
    def _check_admin(self):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_network_head"):
            raise AccessError(self.env._("Only the head of the network sets up integrations."))

    @api.model
    def _cards(self):
        """Cards of the page; modules extend the list.

        Each card: key, title, description, icon, status (off | on | warning | error),
        status_label, dialog (JS registry key or False), sequence.
        """
        return [
            {"key": "fiscal", "title": self.env._("Tax and fiscalization"), "icon": "receipt",
             "description": self.env._("MXIK, fiscal receipt, QR code and the tax operator."), "status": "off",
             "status_label": self.env._("Not connected"), "dialog": False, "sequence": 10},
            {"key": "terminal", "title": self.env._("Bank terminal"), "icon": "card",
             "description": self.env._("Send the payment amount to the terminal and receive the result."), "status": "off",
             "status_label": self.env._("Not connected"), "dialog": False, "sequence": 20},
            {"key": "telegram", "title": self.env._("Telegram bot"), "icon": "telegram",
             "description": self.env._("Order and sales notifications for the company."), "status": "off",
             "status_label": self.env._("Not connected"), "dialog": False, "sequence": 30},
            {"key": "online_pay", "title": self.env._("Click / Payme"), "icon": "wallet",
             "description": self.env._("Online payment providers."), "status": "off",
             "status_label": self.env._("Not connected"), "dialog": False, "sequence": 40},
            {"key": "printer", "title": self.env._("Receipt printer"), "icon": "printer",
             "description": self.env._("Thermal printer, paper width and test receipt."), "status": "on",
             "status_label": self.env._("Browser printing"), "dialog": False, "page": "receipt", "sequence": 50},
            {"key": "scanner", "title": self.env._("Barcode scanner"), "icon": "barcode",
             "description": self.env._("Find a product by its barcode."), "status": "on",
             "status_label": self.env._("Works as a keyboard"), "dialog": False, "sequence": 60},
        ]

    @api.model
    def get_cards(self):
        self._check_admin()
        cards = {}
        for card in self._cards():
            cards[card["key"]] = card  # a module replaces the placeholder of its key
        return sorted(cards.values(), key=lambda c: c.get("sequence", 100))
