import uuid

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloDay(TransactionCase):
    """The working day of a cash desk: what the cashier sees between
    "Open the day" and "Close the day"."""

    def setUp(self):
        super().setUp()
        self.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        self.company = self.env.company
        groups = {"head": "billo_core.group_billo_network_head", "cashier": "billo_core.group_billo_cashier"}
        self.head = new_test_user(self.env, login="billo_day_head", groups=groups["head"],
                                  company_id=self.company.id, company_ids=[self.company.id])
        self.cashier = new_test_user(self.env, login="billo_day_cashier", groups=groups["cashier"],
                                     company_id=self.company.id, company_ids=[self.company.id])
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.company.id)], limit=1)
        desk = self.env["billo.pos"].with_user(self.head).save_cash_desk(
            False, {"name": "Day desk", "company_id": self.company.id, "warehouse_id": warehouse.id})
        self.config = self.env["pos.config"].browse(desk["id"])
        product = self.env["billo.catalog"].with_user(self.head).quick_create(
            {"name": "Day product", "barcode": "2890000000093", "list_price": 1000})["product"]
        self.product = self.env["product.product"].browse(product["id"])
        self.product.write({"available_in_pos": True, "taxes_id": [(5, 0, 0)]})
        self.cash = self.config.payment_method_ids.filtered("is_cash_count")[:1]
        self.day = self.env["billo.pos"].with_user(self.cashier)

    def open_day(self):
        session = self.env["pos.session"].create({"config_id": self.config.id, "user_id": self.cashier.id})
        session.write({"state": "opened", "start_at": fields.Datetime.now()})
        return session

    def sell(self, session, qty, refund=False):
        amount = 1000 * qty
        self.env["pos.order"].with_user(self.cashier).sync_from_ui([{
            "uuid": str(uuid.uuid4()), "session_id": session.id, "company_id": self.company.id,
            "pricelist_id": self.config.pricelist_id.id, "state": "paid", "is_refund": refund,
            "amount_total": amount, "amount_tax": 0, "amount_paid": amount, "amount_return": 0,
            "lines": [[0, 0, {"uuid": str(uuid.uuid4()), "product_id": self.product.id, "qty": qty, "price_unit": 1000,
                              "price_subtotal": amount, "price_subtotal_incl": amount, "discount": 0,
                              "tax_ids": [[6, 0, []]]}]],
            "payment_ids": [[0, 0, {"uuid": str(uuid.uuid4()), "amount": amount, "payment_method_id": self.cash.id}]],
        }])

    def test_no_open_day(self):
        res = self.day.day_summary(self.config.id)
        self.assertFalse(res["open"])
        self.assertTrue(res["pin_user"], "branch staff sign in with the PIN")
        self.assertNotIn("orders", res)

    def test_day_lists_every_sale_since_it_was_opened(self):
        session = self.open_day()
        self.sell(session, 2)
        self.sell(session, 3)
        self.sell(session, -1, refund=True)
        res = self.day.day_summary(self.config.id)
        self.assertTrue(res["open"])
        self.assertEqual(res["session"]["opened_by"], self.cashier.name)
        self.assertTrue(res["session"]["opened_at"])
        totals = res["totals"]
        self.assertEqual((totals["sales"], totals["sales_total"]), (2, 5000))
        self.assertEqual((totals["refunds"], totals["refund_total"]), (1, -1000))
        self.assertEqual(totals["net"], 4000)
        self.assertEqual([(m["cash"], m["amount"]) for m in totals["methods"]], [(True, 4000)])
        orders = res["orders"]
        self.assertEqual([o["total"] for o in orders], [-1000, 3000, 2000], "newest first")
        self.assertEqual([o["refund"] for o in orders], [True, False, False])
        self.assertEqual(orders[1]["cashier"], self.cashier.name)
        self.assertEqual(orders[1]["lines"], [{"name": self.product.display_name, "qty": 3, "total": 3000}])
        self.assertEqual(orders[1]["payments"][0]["amount"], 3000)
        self.assertEqual(res["more"], 0)
        # the closing popup asks for the numbers only
        self.assertNotIn("orders", self.day.day_summary(self.config.id, False))
        # the head (e-mail and password) goes back to the back office after closing
        self.assertFalse(self.env["billo.pos"].with_user(self.head).day_summary(self.config.id)["pin_user"])

    def test_a_new_day_starts_empty(self):
        session = self.open_day()
        self.sell(session, 2)
        session.write({"state": "closed"})
        self.assertFalse(self.day.day_summary(self.config.id)["open"])
        self.open_day()
        res = self.day.day_summary(self.config.id)
        self.assertEqual(res["totals"]["sales"], 0)
        self.assertEqual(res["orders"], [])

    def test_cashier_records_cash_taken_from_the_drawer(self):
        """Cash in / out is open to Billo cashiers (Odoo: its own POS managers and accountants)."""
        session = self.open_day()
        self.assertTrue(self.cashier._has_cash_move_permission())
        session.with_user(self.cashier).try_cash_in_out("out", 50000, "inkassatsiya", False, {"translatedType": "out"})
        line = self.env["account.bank.statement.line"].sudo().search([("pos_session_id", "=", session.id)])
        self.assertEqual(len(line), 1)
        self.assertEqual(line.amount, -50000)
        self.assertIn("inkassatsiya", line.payment_ref)
        outsider = new_test_user(self.env, login="billo_day_outsider", groups="base.group_user",
                                 company_id=self.company.id, company_ids=[self.company.id])
        self.assertFalse(outsider._has_cash_move_permission())
        with self.assertRaises(AccessError):
            session.with_user(outsider).try_cash_in_out("out", 1000, "x", False, {"translatedType": "out"})

    def test_only_staff_of_the_branch(self):
        other = self.env["res.company"].create({"name": "Day other company"})
        stranger = new_test_user(self.env, login="billo_day_stranger", groups="billo_core.group_billo_cashier",
                                 company_id=other.id, company_ids=[other.id])
        self.open_day()
        with self.assertRaises(AccessError):
            self.env["billo.pos"].with_user(stranger).day_summary(self.config.id)
