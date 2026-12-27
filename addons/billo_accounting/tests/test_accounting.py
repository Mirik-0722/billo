from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloAccounting(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.head = new_test_user(cls.env, login="billo_acc_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        cls.accountant = new_test_user(cls.env, login="billo_acc_accountant", groups="billo_core.group_billo_accountant",
                                       company_id=cls.company.id, company_ids=[cls.company.id])
        cls.cashier = new_test_user(cls.env, login="billo_acc_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        Account = cls.env["account.account"].with_company(cls.company)
        cls.income = Account.search([("account_type", "=", "income")], limit=1)
        cls.cogs = Account.search([("account_type", "=", "expense_direct_cost")], limit=1)
        cls.expense = Account.search([("account_type", "=", "expense")], limit=1)
        cls.stock = Account.search([("account_type", "=", "asset_current")], limit=1)
        cls.cash_journal = cls.env["account.journal"].search(
            [("type", "=", "cash"), ("company_id", "in", (cls.company | cls.company.root_id).ids)], limit=1)
        if not cls.cash_journal:
            # a firm that has no cash desk yet has no cash journal either
            cls.cash_journal = cls.env["account.journal"].create(
                {"name": "Test cash", "type": "cash", "code": "TCSH", "company_id": cls.company.id})
        cls.cash = cls.cash_journal.default_account_id
        cls.misc = cls.env["account.journal"].search([("type", "=", "general"), ("company_id", "=", cls.company.id)], limit=1)
        cls.day = fields.Date.from_string("2026-11-15")
        cls.period = "2026-11"
        cls.before = cls.env["billo.accounting"].with_user(cls.accountant).get_data(cls.company.id, cls.period)

    def entry(self, debit, credit, amount, day=None, ref="Test"):
        move = self.env["account.move"].create({
            "move_type": "entry", "journal_id": self.misc.id, "date": day or self.day, "ref": ref,
            "line_ids": [(0, 0, {"account_id": debit.id, "debit": amount, "credit": 0, "name": ref}),
                         (0, 0, {"account_id": credit.id, "debit": 0, "credit": amount, "name": ref})],
        })
        move.action_post()
        return move

    def data(self, user=None):
        return self.env["billo.accounting"].with_user(user or self.accountant).get_data(self.company.id, self.period)

    def test_pl_balance_and_entries(self):
        self.entry(self.cash, self.income, 1000000, ref="POS sessiya")
        self.entry(self.cogs, self.stock, 600000, ref="Tannarx")
        self.entry(self.expense, self.cash, 150000, ref="Ijara")
        self.entry(self.cash, self.income, 999, day=fields.Date.from_string("2026-10-31"), ref="Other month")
        data = self.data()
        b = self.before
        self.assertAlmostEqual(data["pl"]["revenue"] - b["pl"]["revenue"], 1000000)
        self.assertAlmostEqual(data["pl"]["cogs"] - b["pl"]["cogs"], 600000)
        self.assertAlmostEqual(data["pl"]["opex"] - b["pl"]["opex"], 150000)
        self.assertAlmostEqual(data["pl"]["profit"] - b["pl"]["profit"], 250000)
        # acceptance: debit = credit and the balance matches
        self.assertEqual(data["entries"]["difference"], 0)
        self.assertAlmostEqual(data["entries"]["debit"] - b["entries"]["debit"], 1750000)
        self.assertEqual(data["entries"]["count"] - b["entries"]["count"], 3)
        self.assertAlmostEqual(data["balance"]["assets"], data["balance"]["liabilities_equity"], places=2)
        self.assertAlmostEqual(data["cash_bank"]["in"] - b["cash_bank"]["in"], 1000000)
        self.assertAlmostEqual(data["cash_bank"]["out"] - b["cash_bank"]["out"], 150000)
        self.assertEqual(data["entries"]["rows"][0]["amount"] in (150000, 600000, 1000000), True)

    def test_move_lines_and_rights(self):
        move = self.entry(self.cash, self.income, 5000)
        detail = self.env["billo.accounting"].with_user(self.head).get_move(move.id)
        self.assertEqual(len(detail["lines"]), 2)
        self.assertEqual(sum(l["debit"] for l in detail["lines"]), sum(l["credit"] for l in detail["lines"]))
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.cashier).get_data(self.company.id, self.period)
        with self.assertRaises(AccessError):
            self.env["billo.accounting"].with_user(self.accountant).get_data(False, self.period)
        self.assertTrue(self.env["billo.accounting"].with_user(self.head).get_data(False, self.period))
        with self.assertRaises(ValidationError):
            self.env["billo.accounting"].with_user(self.accountant).get_data(self.company.id, "bad")

    def test_checks_and_taxes(self):
        data = self.data()
        keys = [c["key"] for c in data["checks"]]
        self.assertEqual(keys, ["pos", "cogs", "cash_bank", "invoices", "transfers", "taxes"])
        self.assertEqual([c["key"] for c in data["taxes"]["cards"]], ["vat", "profit", "turnover", "payroll"])
        filters = self.env["billo.accounting"].with_user(self.accountant).get_filters()
        self.assertEqual(len(filters["periods"]), 12)
        self.assertFalse(filters["all_allowed"])
