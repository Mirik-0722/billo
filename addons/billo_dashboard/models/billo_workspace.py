from odoo import api, models


class BilloWorkspace(models.AbstractModel):
    _inherit = "billo.workspace"

    @api.model
    def get_bootstrap(self):
        res = super().get_bootstrap()
        res["features"]["dashboard"] = self.env.user.has_group("billo_dashboard.group_billo_dashboard")
        return res
