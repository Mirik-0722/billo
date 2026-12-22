from odoo import _, api, models
from odoo.exceptions import AccessError, ValidationError


class BilloWorkspace(models.AbstractModel):
    _inherit = "billo.workspace"

    @api.model
    def _billo_warehouses(self, companies=None):
        companies = companies if companies is not None else self.env.companies
        # Plain search: multi-company record rules of the current user apply.
        return self.env["stock.warehouse"].search(
            [("company_id", "in", companies.ids)], order="company_id, sequence, id"
        )

    @api.model
    def _billo_get_warehouse(self, warehouse_id, required=True):
        """Return the warehouse sent by the client after checking it.

        The warehouse must exist, be readable by the user and belong to one of
        the companies active in the session.
        """
        if not warehouse_id:
            if required:
                raise ValidationError(_("Select a warehouse first."))
            return self.env["stock.warehouse"]
        try:
            warehouse_id = int(warehouse_id)
        except (TypeError, ValueError):
            raise ValidationError(_("Invalid warehouse identifier.")) from None
        warehouse = self.env["stock.warehouse"].browse(warehouse_id).exists()
        if not warehouse or warehouse.company_id not in self.env.companies:
            raise AccessError(_("Access to this warehouse is not allowed."))
        warehouse.check_access("read")
        return warehouse

    @api.model
    def get_bootstrap(self):
        res = super().get_bootstrap()
        res["warehouses"] = [
            {
                "id": wh.id,
                "name": wh.name,
                "code": wh.code,
                "company_id": wh.company_id.id,
                "company_name": wh.company_id.name,
            }
            for wh in self._billo_warehouses()
        ]
        return res
