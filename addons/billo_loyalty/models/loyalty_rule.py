from odoo import api, fields, models
from odoo.exceptions import ValidationError

ROUNDING = [("1", "1"), ("10", "10"), ("100", "100"), ("1000", "1000")]


class BilloLoyaltyRule(models.Model):
    """Bonus rules of the network (one record per database)."""

    _name = "billo.loyalty.rule"
    _description = "Billo bonus rules"

    name = fields.Char(required=True, default="Billo Bonus")
    enabled = fields.Boolean("Program enabled", default=True)
    accrual_percent = fields.Float("Accrual, % of the purchase", default=2.0)
    point_value = fields.Float("Value of 1 point (so‘m)", default=1.0)
    min_order = fields.Float("Minimal check for accrual (so‘m)", default=0.0)
    max_redeem_percent = fields.Float("Maximal share of a check paid with points, %", default=50.0)
    expiry_days = fields.Integer("Points expire after (days, 0 = never)", default=365)
    rounding = fields.Selection(ROUNDING, "Round accrued points down to", default="1", required=True)
    reserve_minutes = fields.Integer("A reservation is kept (minutes)", default=30)
    excluded_categ_ids = fields.Many2many("product.category", string="Categories without bonus")
    excluded_product_ids = fields.Many2many("product.template", string="Products without bonus")

    @api.constrains("accrual_percent", "point_value", "min_order", "max_redeem_percent", "expiry_days", "reserve_minutes")
    def _check_values(self):
        for rule in self:
            if not 0 <= rule.accrual_percent <= 100:
                raise ValidationError(self.env._("The accrual must be from 0 to 100%."))
            if rule.point_value <= 0:
                raise ValidationError(self.env._("The value of a point must be positive."))
            if rule.min_order < 0:
                raise ValidationError(self.env._("The minimal check cannot be negative."))
            if not 0 <= rule.max_redeem_percent <= 100:
                raise ValidationError(self.env._("The maximal share must be from 0 to 100%."))
            if rule.expiry_days < 0:
                raise ValidationError(self.env._("The expiry cannot be negative."))
            if not 1 <= rule.reserve_minutes <= 24 * 60:
                raise ValidationError(self.env._("A reservation is kept from 1 minute to 24 hours."))

    @api.model
    def _get(self):
        rule = self.sudo().env.ref("billo_loyalty.loyalty_rule", raise_if_not_found=False)
        return rule or self.sudo().search([], limit=1) or self.sudo().create({"name": "Billo Bonus"})

    def _excluded(self, product):
        """True when ``product`` (product.product) earns no bonus."""
        self.ensure_one()
        tmpl = product.product_tmpl_id
        if tmpl in self.excluded_product_ids:
            return True
        categ = tmpl.categ_id
        return bool(categ and self.excluded_categ_ids and categ.search_count(
            [("id", "=", categ.id), ("id", "child_of", self.excluded_categ_ids.ids)], limit=1))

    def _round_points(self, points):
        self.ensure_one()
        step = int(self.rounding or "1")
        return int(points // step) * step if points > 0 else 0
