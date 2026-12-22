from odoo import api, models
from odoo.exceptions import ValidationError


class BilloWorkspace(models.AbstractModel):
    _inherit = "billo.workspace"

    @api.model
    def get_bootstrap(self):
        res = super().get_bootstrap()
        res["must_change_password"] = bool(self.env.user.sudo().billo_must_change_password)
        return res

    @api.model
    def change_my_password(self, old_password, new_password, confirm_password):
        if (new_password or "").strip() and (new_password or "").strip() == (old_password or ""):
            raise ValidationError(self.env._("The new password must be different from the current one."))
        res = super().change_my_password(old_password, new_password, confirm_password)
        self.env.user.sudo().billo_must_change_password = False
        return res
