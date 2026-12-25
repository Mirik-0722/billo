from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloVendorBill(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company.root_id
        cls.head = new_test_user(cls.env, login="billo_bill_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        cls.accountant = new_test_user(cls.env, login="billo_bill_accountant", groups="billo_core.group_billo_accountant",
                                       company_id=cls.company.id, company_ids=[cls.company.id])
        cls.cashier = new_test_user(cls.env, login="billo_bill_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        cls.api = cls.env["billo.accounting"].with_user(cls.accountant)
        cls.today = fields.Date.context_today(cls.env.user)
        cls.period = cls.today.strftime("%Y-%m")
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.product = cls.env["product.product"].create({
            "name": "Bill taglik", "is_storable": True, "list_price": 9000, "standard_price": 5000, "company_id": False})
        cls.other = cls.env["product.product"].create({
            "name": "Bill bo‘tqa", "is_storable": True, "list_price": 20000, "standard_price": 0, "company_id": False})
        branches = cls.env["res.company"].search([("id", "child_of", cls.company.id)])
        branches.write({"inventory_valuation": "periodic", "account_stock_valuation_id": False})
        branches._set_category_defaults()
        cls.tax = cls.env["account.tax"].search(
            [("type_tax_use", "=", "purchase"), ("company_id", "=", cls.company.id), ("amount", "=", 12)], limit=1)

    def receipt(self):
        info = self.env["billo.inventory"].with_user(self.head).with_context(allowed_company_ids=[self.company.id]).create_receipt(
            self.warehouse.id, [{"product_id": self.product.id, "qty": 10}, {"product_id": self.other.id, "qty": 4}])
        return self.env["stock.picking"].browse(info["id"])

    def values(self, picking, **extra):
        form = self.api.get_vendor_bill_form(self.company.id, picking.id)
        prices = {self.product.display_name: 5000, self.other.display_name: 12000}
        return {"date": fields.Date.to_string(self.today), "ref": "EHF-77", "tax_id": self.tax.id,
                "partner_name": "Bill Supplier MChJ", "partner_tin": "301234567",
                "lines": [{"move_id": l["move_id"], "price": prices[l["product"]]} for l in form["lines"]], **extra}

    def invoices(self):
        return self.api.get_data(self.company.id, self.period)["invoices"]

    def test_receipt_becomes_a_posted_supplier_invoice(self):
        picking = self.receipt()
        self.assertIn(picking.id, [r["id"] for r in self.invoices()["pending"]])
        check = next(c for c in self.api.get_data(self.company.id, self.period)["checks"] if c["key"] == "invoices")
        self.assertFalse(check["ok"], "a receipt without an invoice is flagged")
        before = self.api.get_data(self.company.id, self.period)["pl"]
        form = self.api.get_vendor_bill_form(self.company.id, picking.id)
        self.assertEqual(form["tax_id"], self.tax.id)
        self.assertEqual({l["product"]: l["price"] for l in form["lines"]},
                         {self.product.display_name: 5000, self.other.display_name: 0}, "the cost is proposed")
        result = self.api.create_vendor_bill(self.company.id, picking.id, self.values(picking))
        self.assertAlmostEqual(result["untaxed"], 98000)
        self.assertAlmostEqual(result["tax"], 11760)
        self.assertAlmostEqual(result["total"], 109760)
        bill = picking.billo_bill_id
        self.assertEqual((bill.move_type, bill.state, bill.ref), ("in_invoice", "posted", "EHF-77"))
        self.assertEqual(bill.partner_id.vat, "301234567")
        self.assertTrue(bill.partner_id.supplier_rank)
        self.assertEqual(picking.partner_id, bill.partner_id, "the receipt gets its supplier")
        payable = bill.line_ids.filtered(lambda l: l.account_id.account_type == "liability_payable")
        self.assertAlmostEqual(sum(payable.mapped("credit")), 109760)
        self.assertAlmostEqual(sum(bill.line_ids.mapped("debit")), sum(bill.line_ids.mapped("credit")))
        # Cost posting is off: Odoo books the purchase as an expense, the page does not count it as cost again.
        after = self.api.get_data(self.company.id, self.period)["pl"]
        self.assertAlmostEqual(after["purchases_expensed"] - before["purchases_expensed"], 98000)
        self.assertAlmostEqual(after["cogs"], before["cogs"])
        self.assertAlmostEqual(after["profit"], before["profit"])
        data = self.invoices()
        self.assertNotIn(picking.id, [r["id"] for r in data["pending"]])
        row = next(r for r in data["rows"] if r["id"] == bill.id)
        self.assertEqual(row["receipt"], picking.name)
        with self.assertRaises(ValidationError, msg="one receipt, one invoice"):
            self.api.create_vendor_bill(self.company.id, picking.id, self.values(self.receipt()))
        # The same STIR is the same supplier.
        second = self.receipt()
        self.api.create_vendor_bill(self.company.id, second.id, self.values(second, partner_name="Bill Supplier"))
        self.assertEqual(second.billo_bill_id.partner_id, bill.partner_id)
        third = self.receipt()
        self.api.create_vendor_bill(self.company.id, third.id, self.values(
            third, partner_id=bill.partner_id.id, partner_name="", partner_tin="", tax_id=False))
        self.assertAlmostEqual(third.billo_bill_id.amount_tax, 0, msg="a supplier without VAT")

    def test_with_cost_posting_the_goods_go_to_the_stock_account(self):
        stock = self.env["account.account"].with_company(self.company).search([("code", "=", "2920")], limit=1)
        cogs = self.env["account.account"].with_company(self.company).search([("code", "=", "9120")], limit=1)
        self.api.save_policy(self.company.id, {"method": "real_time", "stock_account_id": stock.id, "cogs_account_id": cogs.id})
        self.env.invalidate_all()
        picking = self.receipt()
        self.api.create_vendor_bill(self.company.id, picking.id, self.values(picking))
        lines = picking.billo_bill_id.line_ids
        self.assertAlmostEqual(sum(lines.filtered(lambda l: l.account_id == stock).mapped("debit")), 98000,
                               msg="Odoo debits the stock account, so the stock is no longer negative")

    def test_invoice_is_checked_skipped_and_taken_back(self):
        picking = self.receipt()
        good = self.values(picking)
        for bad in ({"date": fields.Date.to_string(self.today + timedelta(days=1))}, {"date": "x"}, {"lines": []},
                    {"lines": [dict(l, price=-1) for l in good["lines"]]}, {"lines": [dict(l, price=0) for l in good["lines"]]},
                    {"tax_id": 987654}, {"partner_name": ""}, {"partner_tin": "12345"}, {"partner_tin": "30123456A"}):
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.api.create_vendor_bill(self.company.id, picking.id, good | bad)
        self.assertFalse(picking.billo_bill_id)
        for call in (lambda a: a.get_vendor_bill_form(self.company.id, picking.id),
                     lambda a: a.create_vendor_bill(self.company.id, picking.id, good),
                     lambda a: a.skip_vendor_bill(self.company.id, picking.id)):
            with self.assertRaises(AccessError):
                call(self.env["billo.accounting"].with_user(self.cashier))
        result = self.env["billo.accounting"].with_user(self.head).create_vendor_bill(self.company.id, picking.id, good)
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.cashier).cancel_vendor_bill(self.company.id, result["id"])
        self.api.cancel_vendor_bill(self.company.id, result["id"])
        self.assertEqual(self.env["account.move"].browse(result["id"]).state, "cancel")
        self.assertFalse(picking.billo_bill_id)
        self.assertIn(picking.id, [r["id"] for r in self.invoices()["pending"]], "the receipt waits again")
        with self.assertRaises(ValidationError):
            self.api.cancel_vendor_bill(self.company.id, result["id"])
        self.api.skip_vendor_bill(self.company.id, picking.id)
        self.assertNotIn(picking.id, [r["id"] for r in self.invoices()["pending"]])
        with self.assertRaises(ValidationError, msg="a skipped receipt is not invoiced"):
            self.api.create_vendor_bill(self.company.id, picking.id, good)
