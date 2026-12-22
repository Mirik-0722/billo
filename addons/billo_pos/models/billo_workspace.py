from odoo import api, models


class BilloWorkspace(models.AbstractModel):
    _inherit = "billo.workspace"

    @api.model
    def get_bootstrap(self):
        """A cashier who is in the back office gets a link to his cash desk
        (of this computer, or his own one) in the menu."""
        res = super().get_bootstrap()
        user = self.env.user
        if self.env["billo.staff"]._role_of(user.sudo()) == "cashier":
            configs = self._billo_current_device().sudo().pos_config_id | user.sudo().billo_pos_config_id
            config = configs.filtered(lambda c: c.active and c.company_id in user.company_ids)[:1]
            if config:
                res["features"]["cash_desk_url"] = f"/pos/ui?config_id={config.id}&from_backend=1"
        return res
