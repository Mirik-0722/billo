import uuid
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloBankReceipt(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company.root_id
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.head = new_test_user(cls.env, login="billo_rcp_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        cls.accountant = new_test_user(cls.env, login="billo_rcp_accountant", groups="billo_core.group_billo_accountant",
                                       company_id=cls.company.id, company_ids=[cls.company.id])
        cls.cashier = new_test_user(cls.env, login="billo_rcp_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        cls.api = cls.env["billo.accounting"].with_user(cls.accountant)
        cls.today = fields.Date.context_today(cls.env.user)
        cls.period = cls.today.strftime("%Y-%m")
        warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        desk = cls.env["billo.pos"].with_user(cls.head).with_context(allowed_company_ids=[cls.company.id]).save_cash_desk(
            False, {"name": "Receipt desk", "company_id": cls.company.id, "warehouse_id": warehouse.id})
        cls.config = cls.env["pos.config"].browse(desk["id"])
        cls.card = cls.config.payment_method_ids.filtered(cls.env["billo.pos"]._is_card_method)[:1]
        cls.product = cls.env["product.product"].create({
            "name": "Receipt taglik", "type": "consu", "list_price": 1000, "available_in_pos": True,
            "taxes_id": [(5, 0, 0)], "company_id": False})
        Account = cls.env["account.account"].with_company(cls.company)
        cls.fee = Account.search([("code", "=", "9430")], limit=1)
        cls.income = Account.search([("account_type", "=", "income")], limit=1)

    def card_day(self, total=100000):
        """A closed cash desk day with one card sale; returns its waiting line."""
        known = {r["id"] for s in self.api.get_bank_receipts(self.company.id)["sources"] for r in s["rows"]}
        session = self.env["pos.session"].create({"config_id": self.config.id, "user_id": self.head.id})
        order = self.env["pos.order"].create({
            "session_id": session.id, "amount_total": total, "amount_tax": 0, "amount_paid": 0,
            "amount_return": 0, "uuid": str(uuid.uuid4()),
            "lines": [(0, 0, {"product_id": self.product.id, "qty": 1, "price_unit": total,
                              "price_subtotal": total, "price_subtotal_incl": total})],
        })
        order.add_payment({"pos_order_id": order.id, "amount": total, "payment_method_id": self.card.id})
        order._process_saved_order(False)
        session.post_closing_cash_details(0)
        result = session.close_session_from_ui()
        self.assertTrue(result.get("successful"), result)
        rows = [r for s in self.api.get_bank_receipts(self.company.id)["sources"]
                if s["journal_id"] == self.card.journal_id.id for r in s["rows"] if r["id"] not in known]
        self.assertEqual(len(rows), 1, f"the card sales of the day wait for the bank: {rows} {session.name}")
        self.assertEqual(rows[0]["name"], session.name)
        self.assertAlmostEqual(rows[0]["amount"], total)
        return rows[0]

    def values(self, rows, amount, **extra):
        data = self.api.get_bank_receipts(self.company.id)
        return {"line_ids": [r["id"] for r in rows], "amount": amount, "date": fields.Date.to_string(self.today),
                "bank_journal_id": data["bank_journal_id"], "fee_account_id": self.fee.id, **extra}

    def test_receipt_with_a_commission_settles_the_days(self):
        first, second = self.card_day(100000), self.card_day(50000)
        before = self.api.get_data(self.company.id, self.period)["cash_bank"]
        data = self.api.get_bank_receipts(self.company.id)
        self.assertEqual(data["fee_account_id"], self.fee.id, "9430 is proposed for the commission")
        self.assertTrue(data["bank_journal_id"])
        result = self.api.save_bank_receipt(self.company.id, self.values([first, second], 148500, ref="R-17"))
        self.assertAlmostEqual(result["gross"], 150000)
        self.assertAlmostEqual(result["fee"], 1500)
        statement_line = self.env["account.bank.statement.line"].browse(result["id"])
        move = statement_line.move_id
        self.assertEqual(move.state, "posted")
        self.assertTrue(statement_line.is_reconciled)
        bank = statement_line.journal_id.default_account_id
        self.assertAlmostEqual(sum(move.line_ids.filtered(lambda l: l.account_id == bank).mapped("debit")), 148500)
        self.assertAlmostEqual(sum(move.line_ids.filtered(lambda l: l.account_id == self.fee).mapped("debit")), 1500)
        self.assertAlmostEqual(sum(move.line_ids.mapped("debit")), sum(move.line_ids.mapped("credit")))
        waiting = self.env["account.move.line"].browse([first["id"], second["id"]])
        self.assertTrue(all(waiting.mapped("reconciled")), "the days are settled")
        after_data = self.api.get_bank_receipts(self.company.id)
        left = [r["id"] for s in after_data["sources"] for r in s["rows"]]
        self.assertNotIn(first["id"], left)
        self.assertEqual(after_data["recent"][0]["id"], statement_line.id)
        self.assertAlmostEqual(after_data["recent"][0]["fee"], 1500)
        self.assertEqual(self.company.billo_bank_fee_account_id, self.fee, "the account is remembered")
        after = self.api.get_data(self.company.id, self.period)["cash_bank"]
        self.assertAlmostEqual(before["awaiting"] - after["awaiting"], 150000)
        self.assertAlmostEqual(after["bank"] - before["bank"], 148500)
        self.assertEqual(after["unreconciled"], before["unreconciled"], "no statement line is left open")
        # The same days cannot be received twice.
        with self.assertRaises(ValidationError):
            self.api.save_bank_receipt(self.company.id, self.values([first], 100000))

    def test_receipt_is_checked_and_can_be_taken_back(self):
        row = self.card_day(80000)
        for bad in ({"amount": 80001}, {"amount": 0}, {"line_ids": []}, {"bank_journal_id": 0},
                    {"amount": 79000, "fee_account_id": self.income.id},
                    {"date": fields.Date.to_string(self.today + timedelta(days=1))}, {"date": "bad"}):
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.api.save_bank_receipt(self.company.id, self.values([row], 80000) | bad)
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.cashier).get_bank_receipts(self.company.id)
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.cashier).save_bank_receipt(
                self.company.id, self.values([row], 80000))
        line = self.env["account.move.line"].browse(row["id"])
        self.assertFalse(line.reconciled, "a refused receipt changes nothing")
        # Without a commission no expense account is needed.
        result = self.env["billo.accounting"].with_user(self.head).save_bank_receipt(
            self.company.id, self.values([row], 80000, fee_account_id=False))
        self.assertAlmostEqual(result["fee"], 0)
        self.assertTrue(line.reconciled)
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.cashier).cancel_bank_receipt(self.company.id, result["id"])
        self.api.cancel_bank_receipt(self.company.id, result["id"])
        self.assertFalse(line.reconciled, "the day waits for the bank again")
        self.assertAlmostEqual(line.amount_residual, 80000)
        self.assertFalse(self.env["account.bank.statement.line"].search([("id", "=", result["id"]), ("move_id.state", "=", "posted")]))
        with self.assertRaises(ValidationError):
            self.api.cancel_bank_receipt(self.company.id, result["id"])

    def test_old_waiting_sales_are_flagged_and_bonus_is_not_bank_money(self):
        row = self.card_day(30000)
        check = next(c for c in self.api.get_data(self.company.id, self.period)["checks"] if c["key"] == "cash_bank")
        line = self.env["account.move.line"].browse(row["id"])
        old = self.today - timedelta(days=10)
        self.env.cr.execute("UPDATE account_move_line SET date = %s WHERE id = %s", [old, line.id])
        self.env.cr.execute("UPDATE account_move SET date = %s WHERE id = %s", [old, line.move_id.id])
        self.env.invalidate_all()
        data = self.api.get_data(self.company.id, self.period)
        self.assertGreaterEqual(data["cash_bank"]["awaiting_late"], 1)
        check = next(c for c in data["checks"] if c["key"] == "cash_bank")
        self.assertFalse(check["ok"])
        Method = self.env["pos.payment.method"]
        if "billo_is_bonus" in Method._fields:
            bonus = Method.with_context(active_test=False).search([("billo_is_bonus", "=", True)]).journal_id
            sources = {s["journal_id"] for s in self.api.get_bank_receipts(self.company.id)["sources"]}
            self.assertFalse(sources & set(bonus.ids), "bonus points never reach the bank")
