from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloExpenses(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company.root_id
        cls.head = new_test_user(cls.env, login="billo_exp_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        cls.accountant = new_test_user(cls.env, login="billo_exp_accountant", groups="billo_core.group_billo_accountant",
                                       company_id=cls.company.id, company_ids=[cls.company.id])
        cls.cashier = new_test_user(cls.env, login="billo_exp_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        cls.api = cls.env["billo.accounting"].with_user(cls.accountant)
        cls.today = fields.Date.context_today(cls.env.user)
        cls.period = cls.today.strftime("%Y-%m")
        cls.form = cls.api.get_expense_form(cls.company.id)
        cls.bank = next(j for j in cls.form["journals"] if j["kind"] == "bank" and j["company_id"] == cls.company.id)
        cls.rent = cls.form["types"][0]

    def expenses(self):
        return self.api.get_data(self.company.id, self.period)["expenses"]

    def values(self, **extra):
        return {"branch_id": self.company.id, "type_id": self.rent["id"], "amount": 2500000,
                "date": fields.Date.to_string(self.today), "journal_id": self.bank["id"], "note": "Dekabr ijarasi", **extra}

    def test_expense_paid_from_the_bank(self):
        self.assertEqual(len(self.form["types"]), 9, "a new legal entity gets the starting list of types")
        self.assertTrue(all(t["account"] for t in self.form["types"]))
        before = self.api.get_data(self.company.id, self.period)
        row = self.api.save_expense(self.company.id, self.values())
        line = self.env["account.bank.statement.line"].browse(row["id"])
        self.assertTrue(line.is_reconciled, "nothing is left on the suspense account")
        self.assertEqual(line.move_id.state, "posted")
        debit = line.line_ids.filtered("debit")
        credit = line.line_ids.filtered("credit")
        self.assertEqual((debit.account_id.code, debit.debit), (self.rent["account"], 2500000))
        self.assertEqual((credit.account_id, credit.credit), (line.journal_id.default_account_id, 2500000))
        after = self.api.get_data(self.company.id, self.period)
        self.assertAlmostEqual(after["pl"]["opex"] - before["pl"]["opex"], 2500000)
        self.assertAlmostEqual(after["cash_bank"]["bank"] - before["cash_bank"]["bank"], -2500000)
        data = after["expenses"]
        self.assertEqual((data["rows"][0]["id"], data["rows"][0]["type"], data["rows"][0]["note"], data["rows"][0]["origin"]),
                         (row["id"], self.rent["name"], "Dekabr ijarasi", "new"))
        self.assertAlmostEqual(data["entered"] - before["expenses"]["entered"], 2500000)
        self.assertAlmostEqual(data["total"], data["entered"] + data["other"])
        self.assertEqual(next(g for g in data["by_type"] if g["id"] == self.rent["id"])["amount"],
                         2500000 + next((g["amount"] for g in before["expenses"]["by_type"] if g["id"] == self.rent["id"]), 0))
        # a new type with its account; the same name is not created twice
        account = self.form["accounts"][0]
        second = self.api.save_expense(self.company.id, self.values(type_id=False, type_name="  Qo‘riqlash ", account_id=account["id"], amount=300000, note=""))
        self.assertEqual((second["type"], second["note"]), ("Qo‘riqlash", "Qo‘riqlash"))
        third = self.api.save_expense(self.company.id, self.values(type_id=False, type_name="qo‘riqlash", amount=1))
        self.assertEqual(third["type"], "Qo‘riqlash")
        self.assertEqual(len(self.api.get_expense_form(self.company.id)["types"]), 10)
        # taken back: the entry is gone
        self.api.cancel_expense(self.company.id, row["id"])
        self.assertFalse(line.exists())
        self.assertNotIn(row["id"], [r["id"] for r in self.expenses()["rows"]])
        with self.assertRaises(ValidationError):
            self.api.cancel_expense(self.company.id, row["id"])

    def test_expense_is_checked(self):
        for bad in ({"amount": 0}, {"amount": -5}, {"amount": "x"}, {"date": "x"},
                    {"date": fields.Date.to_string(self.today + timedelta(days=1))}, {"journal_id": 987654},
                    {"type_id": 987654}, {"type_id": False}, {"type_id": False, "type_name": "Yangi tur"},
                    {"type_id": False, "type_name": "Yangi tur", "account_id": 987654}):
            with self.assertRaises(ValidationError, msg=str(bad)):
                self.api.save_expense(self.company.id, self.values(**bad))
        with self.assertRaises(AccessError):
            self.api.save_expense(self.company.id, self.values(branch_id=987654))
        desk = self.env["billo.accounting"].with_user(self.cashier)
        for call in (lambda: desk.get_expense_form(self.company.id), lambda: desk.save_expense(self.company.id, self.values()),
                     lambda: desk.assign_cash_out(self.company.id, 1, {}), lambda: desk.cancel_expense(self.company.id, 1)):
            with self.assertRaises(AccessError):
                call()
        self.assertTrue(self.env["billo.accounting"].with_user(self.head).save_expense(self.company.id, self.values())["id"])

    def cash_out(self, amount, reason):
        self.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.company.id)], limit=1)
        desk = self.env["billo.pos"].with_user(self.head).with_context(allowed_company_ids=[self.company.id]).save_cash_desk(
            False, {"name": f"Expense desk {reason}", "company_id": self.company.id, "warehouse_id": warehouse.id})
        session = self.env["pos.session"].create({"config_id": desk["id"], "user_id": self.head.id})
        before = self.env["account.bank.statement.line"].search([], order="id desc", limit=1).id or 0
        session.try_cash_in_out("out", amount, reason, False, {"translatedType": "out"})
        return self.env["account.bank.statement.line"].search([("id", ">", before), ("pos_session_id", "=", session.id)])

    def test_cash_taken_from_a_cash_desk_is_explained(self):
        line = self.cash_out(120000, "taksi")
        self.assertFalse(line.is_reconciled)
        pending = self.expenses()
        self.assertIn(line.id, [p["id"] for p in pending["pending"]])
        self.assertGreaterEqual(pending["pending_total"], 120000)
        transport = next(t for t in self.form["types"] if t["id"] != self.rent["id"])
        row = self.api.assign_cash_out(self.company.id, line.id, {"kind": "expense", "type_id": transport["id"]})
        self.assertEqual((row["type"], row["origin"], row["amount"], row["note"]), (transport["name"], "cash_out", 120000, "taksi"))
        self.assertTrue(line.is_reconciled)
        self.assertEqual(line.line_ids.filtered("debit").account_id.code, transport["account"])
        self.assertEqual(len(line.move_id.line_ids), 2, "the entry of Odoo is changed, no second entry is made")
        data = self.expenses()
        self.assertNotIn(line.id, [p["id"] for p in data["pending"]])
        self.assertIn(line.id, [r["id"] for r in data["rows"]])
        with self.assertRaises(ValidationError, msg="explained once"):
            self.api.assign_cash_out(self.company.id, line.id, {"kind": "expense", "type_id": transport["id"]})
        # taken back: the cash-out stays (the cashier made it) and waits again
        self.api.cancel_expense(self.company.id, line.id)
        self.assertTrue(line.exists())
        self.assertFalse(line.is_reconciled)
        self.assertFalse(line.billo_expense_type_id)
        self.assertIn(line.id, [p["id"] for p in self.expenses()["pending"]])

    def test_cash_taken_to_the_bank_is_not_an_expense(self):
        line = self.cash_out(900000, "inkassatsiya")
        before = self.api.get_data(self.company.id, self.period)
        with self.assertRaises(ValidationError):
            self.api.assign_cash_out(self.company.id, line.id, {"kind": "deposit", "journal_id": 987654})
        row = self.api.assign_cash_out(self.company.id, line.id, {"kind": "deposit", "journal_id": self.bank["id"]})
        deposit = line.billo_deposit_line_id
        self.assertEqual((row["bank"], deposit.amount, deposit.journal_id.id), (deposit.journal_id.name, 900000, self.bank["id"]))
        self.assertTrue(line.is_reconciled and deposit.is_reconciled)
        transit = self.company.transfer_account_id
        self.assertAlmostEqual(sum((line.line_ids | deposit.line_ids).filtered(lambda l: l.account_id == transit).mapped("balance")), 0)
        after = self.api.get_data(self.company.id, self.period)
        self.assertAlmostEqual(after["pl"]["opex"], before["pl"]["opex"], msg="a deposit is not an expense")
        self.assertAlmostEqual(after["cash_bank"]["bank"] - before["cash_bank"]["bank"], 900000)
        self.assertIn(line.id, [d["id"] for d in after["expenses"]["deposits"]])
        self.assertNotIn(line.id, [r["id"] for r in after["expenses"]["rows"]])
        self.api.cancel_expense(self.company.id, line.id)
        self.assertFalse(deposit.exists())
        self.assertFalse(line.is_reconciled)
        self.assertAlmostEqual(self.api.get_data(self.company.id, self.period)["cash_bank"]["bank"], before["cash_bank"]["bank"])
