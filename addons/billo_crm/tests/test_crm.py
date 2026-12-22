import psycopg2

from odoo.exceptions import AccessError, ConcurrencyError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.billo_crm.models.phone import format_phone, mask_phone, normalize_phone
from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged("post_install", "-at_install", "billo")
class TestBilloCrm(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        kw = {"company_id": cls.company.id, "company_ids": [cls.company.id]}
        cls.cashier = new_test_user(cls.env, login="billo_crm_cashier", groups="billo_core.group_billo_cashier", **kw)
        cls.manager = new_test_user(cls.env, login="billo_crm_manager", groups="billo_core.group_billo_branch_manager", **kw)
        cls.head = new_test_user(cls.env, login="billo_crm_head", groups="billo_core.group_billo_network_head", **kw)

    def crm(self, user):
        return self.env["billo.crm"].with_user(user).with_context(allowed_company_ids=[self.company.id])

    def test_phone_normalisation(self):
        same = ["93 123 45 67", "+998931234567", "998 93 123-45-67", "(93) 123 45 67", "00998931234567"]
        self.assertEqual({normalize_phone(p) for p in same}, {"+998931234567"})
        self.assertEqual(normalize_phone("+7 916 123 45 67"), "+79161234567", "other countries keep their code")
        for bad in ["", "123", "8 916 123 45 67", "+998 93 123 45", "abc 93 123 45 67", "+1"]:
            self.assertIsNone(normalize_phone(bad), bad)
        self.assertEqual(format_phone("+998931234567"), "+998 93 123 45 67")
        self.assertEqual(mask_phone("+998901232415"), "+998 90 ••• 24 15")

    def test_cashier_registers_and_finds_by_phone(self):
        crm = self.crm(self.cashier)
        self.assertFalse(crm.find_customer("93 555 11 22")["found"])
        first = crm.register_customer("93 555 11 22", "  Madina   Ergasheva ")
        self.assertTrue(first["created"])
        self.assertEqual(first["name"], "Madina E.", "a cashier sees a short name")
        self.assertEqual(first["phone"], "+998 93 ••• 11 22", "and a masked phone")
        again = self.crm(self.manager).register_customer("+998 93 555 11 22", "Madina")
        self.assertFalse(again["created"], "the same number is the same customer")
        self.assertEqual(again["id"], first["id"])
        found = crm.find_customer("998935551122")
        self.assertTrue(found["found"])
        self.assertEqual(found["customer"]["id"], first["id"])
        partner = self.env["res.partner"].browse(first["id"])
        self.assertFalse(partner.company_id, "shared by all branches")
        self.assertEqual(partner.phone, "+998 93 555 11 22")
        with self.assertRaises(ValidationError):
            crm.register_customer("123", "X")
        with self.assertRaises(ValidationError):
            crm.register_customer("93 555 11 23", " ")

    def test_parallel_registration_is_retried(self):
        """Two cash desks, same number: the database keeps one profile."""
        crm = self.crm(self.cashier)
        crm.register_customer("90 111 22 33", "Aziza Rahimova")
        with mute_logger("odoo.sql_db"), self.assertRaises(ConcurrencyError):
            # what the second request does when its search ran before the first commit
            self.env["billo.crm"]._create_customer("+998901112233", "Aziza R.")
        self.assertEqual(self.env["res.partner"].search_count([("billo_phone", "=", "+998901112233")]), 1)

    def test_other_contacts_are_not_constrained(self):
        Partner = self.env["res.partner"]
        Partner.create({"name": "Supplier A", "phone": "+998 93 999 00 00"})
        Partner.create({"name": "Supplier B", "phone": "+998 93 999 00 00"})
        with mute_logger("odoo.sql_db"), self.assertRaises(psycopg2.errors.UniqueViolation), self.env.cr.savepoint():
            Partner.create([{"name": "C1", "billo_phone": "+998939990000"}, {"name": "C2", "billo_phone": "+998939990000"}])

    def test_rights(self):
        with self.assertRaises(AccessError):
            self.crm(self.cashier).get_customers()
        with self.assertRaises(AccessError):
            self.crm(self.cashier).save_customer(False, "X Y", "93 000 00 01")
        a = self.crm(self.manager).save_customer(False, "Sardor Mirzayev", "97 123 12 30")
        b = self.crm(self.manager).save_customer(False, "Sardor M.", "97 123 12 31")
        with self.assertRaises(ValidationError):
            self.crm(self.manager).save_customer(b["id"], "Sardor M.", "97 123 12 30")  # number of another customer
        with self.assertRaises(AccessError):
            self.crm(self.manager).merge_customers(a["id"], b["id"])
        merged = self.crm(self.head).merge_customers(a["id"], b["id"])
        self.assertEqual(merged["id"], a["id"])
        self.assertFalse(self.env["res.partner"].browse(b["id"]).exists())
        data = self.crm(self.manager).get_customers("97 123 12 30")
        self.assertEqual([c["id"] for c in data["customers"]], [a["id"]])
        self.assertEqual(data["customers"][0]["phone"], "+998 97 ••• 12 30")
        self.assertEqual(data["customers"][0]["name"], "Sardor M.", "short names in the list (design)")
        self.assertIn("Sardor Mirzayev", self.crm(self.manager).export_customers("Sardor"))


@tagged("post_install", "-at_install", "billo")
class TestBilloCrmHistory(TestPoSCommon):
    @classmethod
    def _create_other_currency_config(cls):
        if not cls.env.ref("product.product_category_services", raise_if_not_found=False):
            categ = cls.env["product.category"].create({"name": "Services (test)"})
            cls.env["ir.model.data"].create({
                "module": "product", "name": "product_category_services",
                "model": "product.category", "res_id": categ.id, "noupdate": True,
            })
        return super()._create_other_currency_config()

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.config = cls.basic_config
        cls.product = cls.create_product("Taglik L", cls.categ_basic, 50, 30)
        cls.other_company = cls.env["res.company"].create({"name": "CRM other branch"})
        cls.manager = new_test_user(cls.env, login="billo_crm_hist_manager", groups="billo_core.group_billo_branch_manager",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        cls.other_manager = new_test_user(cls.env, login="billo_crm_hist_other", groups="billo_core.group_billo_branch_manager",
                                          company_id=cls.other_company.id, company_ids=[cls.other_company.id])

    def test_history_only_of_own_branches(self):
        info = self.env["billo.crm"].with_user(self.manager).with_context(
            allowed_company_ids=[self.company.id]).register_customer("91 777 88 99", "Nilufar Saidova")
        customer = self.env["res.partner"].browse(info["id"])
        self.open_new_session()
        self._create_orders([{
            "pos_order_lines_ui_args": [(self.product, 2)],
            "payments": [(self.cash_pm1, 100)],
            "customer": customer,
            "uuid": "00200-010-0001",
        }])
        own = self.env["billo.crm"].with_user(self.manager).with_context(allowed_company_ids=[self.company.id])
        data = own.get_customer(customer.id)
        self.assertEqual(data["purchases"], 1)
        self.assertAlmostEqual(data["total"], 100)
        self.assertEqual(len(data["orders"]), 1)
        other = self.env["billo.crm"].with_user(self.other_manager).with_context(allowed_company_ids=[self.other_company.id])
        data = other.get_customer(customer.id)
        self.assertEqual(data["name"], "Nilufar Saidova", "the profile is shared")
        self.assertEqual((data["purchases"], data["orders"]), (0, []), "sales of another branch stay hidden")
