import hmac

from odoo import api, models
from odoo.exceptions import ValidationError
from odoo.http import request

from .billo_device import DEVICE_COOKIE


class BilloWorkspace(models.AbstractModel):
    _inherit = "billo.workspace"

    @api.model
    def _billo_current_device(self):
        token = request.httprequest.cookies.get(DEVICE_COOKIE) if request else None
        device = self.env["billo.device"]._billo_from_token(token)
        if device and device.company_id in self.env.user.company_ids:
            return device
        return self.env["billo.device"].sudo().browse()

    @api.model
    def get_bootstrap(self):
        res = super().get_bootstrap()
        user = self.env.user
        device = self._billo_current_device()
        res["pin"] = {
            "can_have_pin": user._billo_pin_allowed(),
            "has_pin": bool(user.sudo().billo_pin_digest),
            "can_manage_devices": user.has_group("billo_core.group_billo_branch_manager"),
            "device": device._billo_info() if device else False,
        }
        return res

    @api.model
    def change_my_pin(self, current_pin, new_pin, confirm_pin):
        """A PIN employee replaces his own PIN (the current PIN is required)."""
        self._billo_check_user()
        user = self.env.user
        if not user._billo_pin_allowed():
            raise ValidationError(user._billo_pin_refused_message())
        digest = user.sudo().billo_pin_digest
        if not digest or not isinstance(current_pin, str) or not hmac.compare_digest(digest, user._billo_pin_digest(current_pin.strip())):
            raise ValidationError(self.env._("The current PIN is wrong."))
        new_pin = (new_pin or "").strip()
        if new_pin != (confirm_pin or "").strip():
            raise ValidationError(self.env._("The PIN and its confirmation do not match."))
        if new_pin == current_pin.strip():
            raise ValidationError(self.env._("The new PIN must be different from the current one."))
        user._billo_set_pin(new_pin)
        return True
