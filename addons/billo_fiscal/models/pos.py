import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class PosOrder(models.Model):
    _inherit = "pos.order"

    def _process_saved_order(self, draft):
        order_id = super()._process_saved_order(draft)
        if not draft and self.state in ("paid", "done", "invoiced"):
            # The fiscal queue never blocks the sale: a problem waits for a retry.
            try:
                with self.env.cr.savepoint():
                    self.env["billo.fiscal.document"]._enqueue(self)
            except Exception:
                _logger.exception("Fiscal document of order %s not queued", self.name)
        return order_id


class BilloPos(models.AbstractModel):
    _inherit = "billo.pos"

    @api.model
    def _shift_checks(self, session):
        checks = super()._shift_checks(session)
        summary = self.env["billo.fiscal.document"].shift_summary(session)
        if summary["configured"]:
            ok = not summary["waiting"] and not summary["failed"] and abs(summary["pos"] - summary["fiscal"]) < 0.01
            checks.append({"key": "fiscal", "ok": ok, "label": self.env._("Fiscal receipts"),
                           "pos": summary["pos"], "other": summary["fiscal"],
                           "note": self.env._("waiting: %(w)s, need attention: %(f)s", w=summary["waiting"], f=summary["failed"])})
        return checks
