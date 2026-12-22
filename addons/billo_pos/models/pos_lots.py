"""Lots and expiry dates at the cash desk (B04 / T20).

* The cashier picks only lots that are not expired, the earliest expiry
  first (FEFO). Lots cannot be invented at the cash desk.
* An order that still sold an expired lot (offline sale, the lot list could
  not be checked) is kept, never lost, and flagged for the branch manager.
"""
import logging

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_compare

_logger = logging.getLogger(__name__)


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    @api.constrains("qty", "refunded_orderline_id")
    def _check_billo_refund_qty(self):
        """A product is never returned more times than it was sold (also offline / RPC)."""
        for origin in self.refunded_orderline_id:
            refunded = sum(abs(line.qty) for line in origin.refund_orderline_ids
                           if line.order_id.state != "cancel")
            if float_compare(refunded, abs(origin.qty), precision_rounding=origin.product_id.uom_id.rounding or 0.01) > 0:
                raise ValidationError(self.env._(
                    "%(product)s: you cannot return more than was sold (%(qty)s).",
                    product=origin.product_id.display_name, qty=abs(origin.qty)))

    @api.model
    def get_existing_lots(self, company_id, config_id, product_id):
        lots = super().get_existing_lots(company_id, config_id, product_id)
        if not lots:
            return lots
        records = self.env["stock.lot"].sudo().browse([lot["id"] for lot in lots])
        now = fields.Datetime.now()
        expiry = {lot.id: lot.expiration_date for lot in records}
        result = []
        for lot in lots:
            date = expiry.get(lot["id"])
            if date and date <= now:
                continue  # expired lots are not sold
            lot["expiration_date"] = fields.Date.to_string(date.date()) if date else False
            result.append(lot)
        result.sort(key=lambda lot: (lot["expiration_date"] or "9999-12-31", lot["name"]))
        return result


class PosOrder(models.Model):
    _inherit = "pos.order"

    billo_expired_lots = fields.Char("Expired lots sold", readonly=True, copy=False)

    def _process_saved_order(self, draft):
        order_id = super()._process_saved_order(draft)
        if not draft and not self.is_refund:
            try:
                with self.env.cr.savepoint():
                    self._billo_check_expired_lots()
            except Exception:  # a check never blocks a sale
                _logger.exception("Expiry check of order %s failed", self.name)
        return order_id

    def _billo_check_expired_lots(self):
        self.ensure_one()
        when = self.date_order or fields.Datetime.now()
        expired = []
        for line in self.lines.filtered(lambda l: l.pack_lot_ids and l.product_id.use_expiration_date):
            names = line.pack_lot_ids.mapped("lot_name")
            lots = self.env["stock.lot"].sudo().search([
                ("product_id", "=", line.product_id.id), ("name", "in", names),
                ("expiration_date", "!=", False), ("expiration_date", "<=", when),
            ])
            expired += [f"{line.product_id.display_name}: {lot.name}" for lot in lots]
        if expired:
            text = ", ".join(expired)[:500]
            self.sudo().billo_expired_lots = text
            self.sudo().message_post(body=Markup("<p>%s</p>") % self.env._(
                "Expired lot sold (the cash desk could not check it): %s", text))


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    def _get_picking_type_create_values(self, max_sequence):
        values, max_sequence = super()._get_picking_type_create_values(max_sequence)
        if "pos_type_id" in values:
            values["pos_type_id"].update({"use_create_lots": False, "use_existing_lots": True})
        return values, max_sequence


class BilloPosLots(models.AbstractModel):
    _inherit = "billo.pos"

    @api.model
    def _set_lot_policy_all(self):
        """Cash desks choose existing lots only (runs on install / update)."""
        types = self.env["stock.warehouse"].sudo().with_context(active_test=False).search([]).pos_type_id
        types.filtered(lambda t: t.use_create_lots or not t.use_existing_lots).write(
            {"use_create_lots": False, "use_existing_lots": True})
