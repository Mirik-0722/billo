from odoo import models


class BilloCatalog(models.AbstractModel):
    _inherit = "billo.catalog"

    def set_active(self, product_ids, active):
        # Billo archives with write(): run the Odoo POS guard explicitly so a
        # product is not pulled from an open shift.
        if not active and isinstance(product_ids, list) and product_ids:
            products = self.env["product.product"].with_context(active_test=False).browse(
                [int(pid) for pid in product_ids]).exists()
            products.product_tmpl_id._ensure_unused_in_pos()
        return super().set_active(product_ids, active)
