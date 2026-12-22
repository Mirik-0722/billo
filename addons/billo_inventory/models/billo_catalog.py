from odoo import api, models


class BilloCatalog(models.AbstractModel):
    _inherit = "billo.catalog"

    @api.model
    def _prepare_vals(self, vals, product=None):
        res = super()._prepare_vals(vals, product=product)
        if "tracking" in res:
            # a Billo lot always carries an expiry date (baby food, creams…)
            res["use_expiration_date"] = res["tracking"] == "lot"
        return res

    @api.model
    def _product_info(self, product, warehouse=None, show_cost=False):
        info = super()._product_info(product, warehouse=warehouse, show_cost=show_cost)
        info["use_expiration_date"] = product.use_expiration_date
        return info


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    @api.model
    def _billo_set_fefo_all(self):
        self.sudo().with_context(active_test=False).search([])._billo_set_fefo()

    def _billo_set_fefo(self):
        fefo = self.env.ref("product_expiry.removal_fefo", raise_if_not_found=False)
        if fefo:
            self.view_location_id.filtered(lambda l: not l.removal_strategy_id).sudo().removal_strategy_id = fefo

    @api.model_create_multi
    def create(self, vals_list):
        warehouses = super().create(vals_list)
        warehouses._billo_set_fefo()
        return warehouses
