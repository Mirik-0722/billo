import datetime
import uuid

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloPosStockFlow(TransactionCase):
    """T06 (100 → sell 3 → return 1 → 98) and T20 (expired lot at the cash desk)."""

    def setUp(self):
        super().setUp()
        self.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        self.company = self.env.company
        self.head = new_test_user(self.env, login="billo_flow_head", groups="billo_core.group_billo_network_head",
                                  company_id=self.company.id, company_ids=[self.company.id])
        self.warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.company.id)], limit=1)
        desk = self.env["billo.pos"].with_user(self.head).save_cash_desk(
            False, {"name": "Flow desk", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        self.config = self.env["pos.config"].browse(desk["id"])
        self.session = self.env["pos.session"].create({"config_id": self.config.id, "user_id": self.head.id})
        self.cash = self.config.payment_method_ids.filtered("is_cash_count")[:1]
        self.inv = self.env["billo.inventory"].with_user(self.head)

    def qty(self, product):
        return product.with_context(warehouse_id=self.warehouse.id).qty_available

    def sell(self, product, qty, lots=None, refund_of=None):
        values = {"product_id": product.id, "qty": qty, "price_unit": 1000,
                  "price_subtotal": 1000 * qty, "price_subtotal_incl": 1000 * qty}
        if lots:
            values["pack_lot_ids"] = [(0, 0, {"lot_name": name}) for name in lots]
        if refund_of:
            values["refunded_orderline_id"] = refund_of.id
        order = self.env["pos.order"].create({
            "session_id": self.session.id, "amount_total": 1000 * qty, "amount_tax": 0, "amount_paid": 0,
            "amount_return": 0, "uuid": str(uuid.uuid4()), "lines": [(0, 0, values)],
        })
        order.add_payment({"pos_order_id": order.id, "amount": 1000 * qty, "payment_method_id": self.cash.id})
        order._process_saved_order(False)
        return order

    def test_t06_sale_and_return(self):
        product = self.env["product.product"].create({
            "name": "T06 taglik", "is_storable": True, "available_in_pos": True, "taxes_id": [(5, 0, 0)]})
        self.inv.create_receipt(self.warehouse.id, [{"product_id": product.id, "qty": 100}], request_key=str(uuid.uuid4()))
        self.assertEqual(self.qty(product), 100)
        sale = self.sell(product, 3)
        self.assertEqual(self.qty(product), 97)
        refund = self.sell(product, -1, refund_of=sale.lines)
        self.assertEqual(self.qty(product), 98)
        self.assertEqual(refund.refunded_order_id, sale, "the return is linked to the original sale")
        self.assertEqual(sale.lines.refunded_qty, 1)
        with self.assertRaises(ValidationError):
            self.sell(product, -3, refund_of=sale.lines)  # 1 + 3 > 3 sold

    def test_t20_expired_lot_is_not_sold(self):
        product = self.env["product.product"].create({
            "name": "T20 bo‘tqa", "is_storable": True, "tracking": "lot", "use_expiration_date": True,
            "available_in_pos": True, "taxes_id": [(5, 0, 0)]})
        today = fields.Date.today()
        self.inv.create_receipt(self.warehouse.id, [
            {"product_id": product.id, "qty": 5, "lot_name": "T20-OLD",
             "expiration_date": fields.Date.to_string(today - datetime.timedelta(days=1))},
            {"product_id": product.id, "qty": 5, "lot_name": "T20-LATE",
             "expiration_date": fields.Date.to_string(today + datetime.timedelta(days=90))},
            {"product_id": product.id, "qty": 5, "lot_name": "T20-SOON",
             "expiration_date": fields.Date.to_string(today + datetime.timedelta(days=20))},
        ], request_key=str(uuid.uuid4()))
        self.assertFalse(self.config.picking_type_id.use_create_lots, "no lot invented at the cash desk")
        self.assertTrue(self.config.picking_type_id.use_existing_lots)
        lots = self.env["pos.order.line"].with_user(self.head).get_existing_lots(
            self.company.id, self.config.id, product.id)
        self.assertEqual([lot["name"] for lot in lots], ["T20-SOON", "T20-LATE"],
                         "the expired lot is not offered; the earliest expiry first")
        ok = self.sell(product, 1, lots=["T20-SOON"])
        self.assertFalse(ok.billo_expired_lots)
        # an offline sale could not check the list: the order is kept and flagged
        flagged = self.sell(product, 1, lots=["T20-OLD"])
        self.assertIn("T20-OLD", flagged.billo_expired_lots)
        self.assertEqual(flagged.state, "paid")
