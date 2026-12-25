import uuid

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloAccountingPolicy(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company.root_id
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.head = new_test_user(cls.env, login="billo_pol_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        cls.accountant = new_test_user(cls.env, login="billo_pol_accountant", groups="billo_core.group_billo_accountant",
                                       company_id=cls.company.id, company_ids=[cls.company.id])
        cls.cashier = new_test_user(cls.env, login="billo_pol_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        cls.api = cls.env["billo.accounting"].with_user(cls.accountant)
        # The tests start from a legal entity that posts no cost, whatever the database had.
        branches = cls.env["res.company"].search([("id", "child_of", cls.company.id)])
        branches.write({"inventory_valuation": "periodic", "account_stock_valuation_id": False})
        branches._set_category_defaults()
        cls.period = fields.Date.context_today(cls.env.user).strftime("%Y-%m")
        Account = cls.env["account.account"].with_company(cls.company)
        cls.stock = Account.search([("code", "=", "2920")], limit=1)
        cls.cogs = Account.search([("code", "=", "9120")], limit=1)
        cls.income = Account.search([("account_type", "=", "income")], limit=1)
        warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        desk = cls.env["billo.pos"].with_user(cls.head).with_context(allowed_company_ids=[cls.company.id]).save_cash_desk(
            False, {"name": "Policy desk", "company_id": cls.company.id, "warehouse_id": warehouse.id})
        cls.config = cls.env["pos.config"].browse(desk["id"])
        cls.product = cls.env["product.product"].create({
            "name": "Policy taglik", "is_storable": True, "list_price": 1000, "standard_price": 600,
            "available_in_pos": True, "taxes_id": [(5, 0, 0)], "company_id": False})
        cls.env["stock.quant"]._update_available_quantity(cls.product, warehouse.lot_stock_id, 10)

    def sell_and_close(self, qty=2):
        session = self.env["pos.session"].create({"config_id": self.config.id, "user_id": self.head.id})
        order = self.env["pos.order"].create({
            "session_id": session.id, "amount_total": 1000 * qty, "amount_tax": 0, "amount_paid": 0,
            "amount_return": 0, "uuid": str(uuid.uuid4()),
            "lines": [(0, 0, {"product_id": self.product.id, "qty": qty, "price_unit": 1000,
                              "price_subtotal": 1000 * qty, "price_subtotal_incl": 1000 * qty})],
        })
        order.add_payment({"pos_order_id": order.id, "amount": 1000 * qty,
                           "payment_method_id": self.config.payment_method_ids.filtered("is_cash_count")[:1].id})
        order._process_saved_order(False)
        session.post_closing_cash_details(1000 * qty)
        result = session.close_session_from_ui()
        self.assertTrue(result.get("successful"), result)
        return session

    def pl(self):
        return self.api.get_data(self.company.id, self.period)["pl"]

    def test_policy_is_read_and_guarded(self):
        policy = self.api.get_policy(self.company.id)
        self.assertEqual(policy["method"], "off")
        self.assertEqual(policy["company_id"], self.company.id)
        self.assertTrue(policy["can_edit"])
        self.assertEqual(policy["stock_account_id"], self.stock.id, "2920 is proposed")
        self.assertEqual(policy["cogs_account_id"], self.cogs.id, "9120 is proposed")
        self.assertGreaterEqual(policy["stock_value"], 6000)
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.cashier).get_policy(self.company.id)
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.cashier).save_policy(self.company.id, {"method": "off"})
        with self.assertRaises(ValidationError):
            self.api.save_policy(self.company.id, {"method": "other"})
        with self.assertRaises(ValidationError):
            self.api.save_policy(self.company.id, {"method": "real_time", "cogs_account_id": self.cogs.id})
        with self.assertRaises(ValidationError, msg="an income account is not a stock account"):
            self.api.save_policy(self.company.id, {"method": "real_time", "stock_account_id": self.income.id,
                                                   "cogs_account_id": self.cogs.id})
        self.assertEqual(self.company.inventory_valuation, "periodic")

    def test_without_posting_the_cost_is_an_estimate(self):
        before = self.pl()
        session = self.sell_and_close()
        self.assertFalse(session.move_id.line_ids.filtered(lambda l: l.account_id == self.cogs), "no cost in the entry")
        after = self.pl()
        self.assertAlmostEqual(after["revenue"] - before["revenue"], 2000)
        self.assertAlmostEqual(after["cogs_posted"] - before["cogs_posted"], 0)
        self.assertAlmostEqual(after["cogs_estimate"] - before["cogs_estimate"], 1200)
        self.assertAlmostEqual(after["cogs"] - before["cogs"], 1200)
        self.assertAlmostEqual(after["gross"] - before["gross"], 800)
        self.assertAlmostEqual(after["profit"] - before["profit"], 800)
        data = self.api.get_data(self.company.id, self.period)
        self.assertFalse(data["cost_posted"])
        check = next(c for c in data["checks"] if c["key"] == "cogs")
        self.assertFalse(check["ok"])

    def test_with_posting_odoo_puts_the_cost_into_the_entry_of_the_day(self):
        branch = self.env["res.company"].create({"name": "Policy branch", "parent_id": self.company.id})
        policy = self.api.save_policy(self.company.id, {
            "method": "real_time", "stock_account_id": self.stock.id, "cogs_account_id": self.cogs.id})
        self.assertEqual(policy["method"], "real_time")
        self.assertEqual(branch.inventory_valuation, "real_time", "the branches follow the legal entity")
        self.assertEqual(branch.account_stock_valuation_id, self.stock)
        self.env.invalidate_all()
        self.assertEqual(self.product.with_company(self.company).valuation, "real_time")
        before = self.pl()
        session = self.sell_and_close()
        lines = session.move_id.line_ids
        self.assertAlmostEqual(sum(lines.filtered(lambda l: l.account_id == self.cogs).mapped("debit")), 1200)
        self.assertAlmostEqual(sum(lines.filtered(lambda l: l.account_id == self.stock).mapped("credit")), 1200)
        self.assertAlmostEqual(sum(lines.mapped("debit")), sum(lines.mapped("credit")))
        after = self.pl()
        self.assertAlmostEqual(after["cogs_posted"] - before["cogs_posted"], 1200)
        self.assertAlmostEqual(after["cogs_estimate"] - before["cogs_estimate"], 0, msg="nothing is counted twice")
        self.assertAlmostEqual(after["gross"] - before["gross"], 800)
        data = self.api.get_data(self.company.id, self.period)
        self.assertTrue(data["cost_posted"])
        self.assertTrue(next(c for c in data["checks"] if c["key"] == "cogs")["ok"])
        # The accountant of a branch sees the policy and cannot change it.
        local = new_test_user(self.env, login="billo_pol_branch", groups="billo_core.group_billo_accountant",
                              company_id=branch.id, company_ids=[branch.id])
        seen = self.env["billo.accounting"].with_user(local).get_policy(branch.id)
        self.assertEqual(seen["company_id"], self.company.id)
        self.assertFalse(seen["can_edit"])
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(local).save_policy(branch.id, {"method": "off"})
        self.assertEqual(self.api.save_policy(self.company.id, {"method": "off"})["method"], "off")
        self.assertEqual(branch.inventory_valuation, "periodic")
