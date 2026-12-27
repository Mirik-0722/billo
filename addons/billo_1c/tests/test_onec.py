import base64
import io
import zipfile

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloOnec(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.accountant = new_test_user(cls.env, login="billo_1c_accountant", groups="billo_core.group_billo_accountant",
                                       company_id=cls.company.id, company_ids=[cls.company.id])
        cls.head = new_test_user(cls.env, login="billo_1c_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        Account = cls.env["account.account"].with_company(cls.company)
        cls.income = Account.search([("account_type", "=", "income")], limit=1)
        cls.cash_journal = cls.env["account.journal"].search(
            [("type", "=", "cash"), ("company_id", "in", (cls.company | cls.company.root_id).ids)], limit=1)
        if not cls.cash_journal:
            # a firm that has no cash desk yet has no cash journal either
            cls.cash_journal = cls.env["account.journal"].create(
                {"name": "Test cash", "type": "cash", "code": "TCSH", "company_id": cls.company.id})
        cls.misc = cls.env["account.journal"].search([("type", "=", "general"), ("company_id", "=", cls.company.id)], limit=1)
        cls.period = "2026-09"

    def entry(self, amount):
        move = self.env["account.move"].create({
            "move_type": "entry", "journal_id": self.misc.id, "date": fields.Date.from_string("2026-09-10"), "ref": "1C test",
            "line_ids": [(0, 0, {"account_id": self.cash_journal.default_account_id.id, "debit": amount, "name": "x"}),
                         (0, 0, {"account_id": self.income.id, "credit": amount, "name": "x"})],
        })
        move.action_post()
        return move

    def api(self, user=None):
        return self.env["billo.onec.package"].with_user(user or self.accountant)

    def test_package_once_then_new_version(self):
        move = self.entry(250000)
        first = self.api().prepare(self.company.id, self.period)
        self.assertEqual(first["version"], 1)
        again = self.api().prepare(self.company.id, self.period)
        self.assertTrue(again.get("repeated"), "the same data gives the same package")
        self.assertEqual(again["id"], first["id"])
        package = self.env["billo.onec.package"].browse(first["id"])
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(package.data)))
        self.assertEqual(sorted(archive.namelist()), ["cash_bank.csv", "entries.csv", "invoices.csv", "package.csv"])
        entries = archive.read("entries.csv").decode("utf-8-sig")
        self.assertIn(f"-line-{move.line_ids[0].id};", entries, "each row has a stable external ID")
        manifest = archive.read("package.csv").decode("utf-8-sig")
        self.assertIn(self.period, manifest)
        self.assertIn(first["external_id"], manifest)
        self.entry(1000)
        second = self.api().prepare(self.company.id, self.period)
        self.assertEqual(second["version"], 2)
        self.assertEqual(package.state, "superseded")
        # stable IDs: the first entry keeps its ID in the new version
        new_entries = zipfile.ZipFile(io.BytesIO(base64.b64decode(
            self.env["billo.onec.package"].browse(second["id"]).data))).read("entries.csv").decode("utf-8-sig")
        self.assertIn(f"-line-{move.line_ids[0].id};", new_entries)

    def test_import_mark_and_rights(self):
        self.entry(5000)
        info = self.api().prepare(self.company.id, self.period)
        with self.assertRaises(AccessError):
            self.api(self.head).mark_imported(info["id"], "x")
        done = self.api().mark_imported(info["id"], "checked by the accountant")
        self.assertEqual(done["state"], "imported")
        with self.assertRaises(UserError):
            self.api().mark_imported(info["id"], "again")
        with self.assertRaises(UserError):
            self.env["billo.onec.package"].browse(info["id"]).write({"state": "prepared"})
        with self.assertRaises(ValidationError):
            self.api(self.head).prepare(False, self.period)
        exchange = self.api().get_exchange(self.company.id, self.period)
        self.assertTrue(exchange["packages"])
        self.assertIn("moves", exchange["preview"])


@tagged("post_install", "-at_install", "billo")
class TestBilloOnecDownload(HttpCase):
    def test_download_needs_rights(self):
        response = self.url_open("/billo/1c/package/1", allow_redirects=False)
        self.assertIn(response.status_code, (303, 302, 404))
