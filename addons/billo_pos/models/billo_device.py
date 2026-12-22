from odoo import fields, models


class BilloDevice(models.Model):
    _inherit = "billo.device"

    # The cash desk this computer is (set with "Connect this computer").
    pos_config_id = fields.Many2one("pos.config", index=True, ondelete="set null")

    def _billo_info(self):
        info = super()._billo_info()
        info.update(pos_config_id=self.sudo().pos_config_id.id or False)
        return info

    def _billo_after_pin_url(self, user):
        """A cashier opens the cash desk of this computer right away (or, on a
        computer not connected to a cash desk, his own cash desk)."""
        url = super()._billo_after_pin_url(user)
        if url or self.env["billo.staff"]._role_of(user.sudo()) != "cashier":
            return url
        for config in (self.sudo().pos_config_id, user.sudo().billo_pos_config_id):
            if config and config.active and config.company_id == self.company_id:
                # from_backend=1: the cash-desk computer is shared, and while the
                # shift stays open Odoo would start from the data cached by the
                # previous cashier, his name included. This makes it ask the
                # server again, so the sale belongs to who entered the PIN.
                return f"/pos/ui?config_id={config.id}&from_backend=1"
        return url
