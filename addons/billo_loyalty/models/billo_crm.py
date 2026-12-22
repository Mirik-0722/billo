from odoo import api, models


class BilloCrm(models.AbstractModel):
    _inherit = "billo.crm"

    @api.model
    def _bonus_balances(self, partners):
        """Bonus balance in so‘m (points × value of a point)."""
        if not partners:
            return {}
        rule = self.env["billo.loyalty.rule"]._get()
        accounts = self.env["billo.loyalty.account"].sudo().search([("partner_id", "in", partners.ids)])
        balances = {pid: 0 for pid in partners.ids}
        for account in accounts:
            balances[account.partner_id.id] = account.balance * rule.point_value
        return balances
