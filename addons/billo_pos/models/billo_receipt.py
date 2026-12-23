from odoo import api, models
from odoo.exceptions import AccessError, ValidationError

from .res_company import PAPER_WIDTHS

FIELDS = ("shop", "branch_line", "footer", "width", "show_bonus")


class BilloReceipt(models.AbstractModel):
    """Server API of the Billo "Receipt design" page."""

    _name = "billo.receipt"
    _description = "Billo receipt design API"

    @api.model
    def _check_manager(self):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_branch_manager"):
            raise AccessError(self.env._("You are not allowed to change the receipt."))
        return self.env.user.company_ids

    @api.model
    def _info(self, company):
        company = company.sudo()
        return {
            "company_id": company.id,
            "company": company.name,
            "shop": company.billo_receipt_shop or company.name,
            "branch_line": company.billo_receipt_branch_line or ", ".join(
                p for p in (company.city, company.street) if p),
            "footer": company.billo_receipt_footer or self.env._("Thank you for your purchase!"),
            "width": company.billo_receipt_width or "80",
            "show_bonus": company.billo_receipt_show_bonus,
            # The sample shows dishes and an order number for a fast-food branch.
            "food": bool(self.env["pos.config"].sudo().search_count(
                [("company_id", "=", company.id), ("billo_mode", "=", "food")], limit=1)),
        }

    @api.model
    def get_receipts(self):
        companies = self._check_manager()
        return {
            "receipts": [self._info(c) for c in companies.sorted("name")],
            "widths": [{"value": v, "label": label} for v, label in PAPER_WIDTHS],
        }

    @api.model
    def save_receipt(self, company_id, vals, all_branches=False):
        companies = self._check_manager()
        vals = vals or {}
        targets = companies if all_branches else companies.filtered(lambda c: c.id == int(company_id or 0))
        if not targets:
            raise AccessError(self.env._("This branch is not available."))
        shop = (vals.get("shop") or "").strip()
        branch_line = (vals.get("branch_line") or "").strip()
        footer = (vals.get("footer") or "").strip()
        width = str(vals.get("width") or "80")
        if not shop:
            raise ValidationError(self.env._("Enter the shop name."))
        if len(shop) > 40 or len(branch_line) > 80 or len(footer) > 120:
            raise ValidationError(self.env._("The text is too long for a receipt."))
        if width not in dict(PAPER_WIDTHS):
            raise ValidationError(self.env._("Choose 58 mm or 80 mm."))
        common = {
            "billo_receipt_shop": shop,
            "billo_receipt_footer": footer,
            "billo_receipt_width": width,
            "billo_receipt_show_bonus": bool(vals.get("show_bonus")),
        }
        for company in targets:
            # The branch line belongs to one branch: copied only to the edited one.
            values = dict(common)
            if company.id == int(company_id or 0) or len(targets) == 1:
                values["billo_receipt_branch_line"] = branch_line
            company.sudo().write(values)
        main = targets.filtered(lambda c: c.id == int(company_id or 0))[:1] or targets[:1]
        return self._info(main)
