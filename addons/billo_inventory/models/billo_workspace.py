from odoo import api, models


class BilloWorkspace(models.AbstractModel):
    _inherit = "billo.workspace"

    @api.model
    def get_bootstrap(self):
        res = super().get_bootstrap()
        user = self.env.user
        res["features"].update({
            "receipts": user.has_group("stock.group_stock_user"),
            "inventory_adjust": user.has_group("stock.group_stock_manager"),
        })
        return res
