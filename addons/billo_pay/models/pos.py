from odoo import api, fields, models

from .providers import PROVIDERS


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    billo_pay_provider = fields.Char("Payment provider", readonly=True, index=True)

    @api.model
    def _load_pos_data_fields(self, config):
        return super()._load_pos_data_fields(config) + ["billo_pay_provider"]


class BilloPos(models.AbstractModel):
    _inherit = "billo.pos"

    @api.model
    def _special_journal_codes(self):
        return super()._special_journal_codes() + [a.journal_code for a in PROVIDERS.values()]

    @api.model
    def _prepare_payment_methods(self, config):
        """A cash desk created later gets the providers of its branch too."""
        super()._prepare_payment_methods(config)
        accounts = self.env["billo.pay.account"].sudo().search([("company_id", "=", config.company_id.id)])
        for account in accounts.filtered(lambda a: a.provider in PROVIDERS):
            account._ensure_method()

    @api.model
    def _shift_checks(self, session):
        checks = super()._shift_checks(session)
        for row in self.env["billo.pay.payment"].sudo()._reconcile(session):
            checks.append({
                "key": f"pay_{row['provider']}", "label": row["label"],
                "ok": not row["difference"] and not row["unknown"] and not row["review"],
                "pos": row["pos"], "other": row["provider_total"],
                "note": self.env._("unknown: %(u)s, to review: %(r)s", u=row["unknown"], r=row["review"]),
            })
        return checks
