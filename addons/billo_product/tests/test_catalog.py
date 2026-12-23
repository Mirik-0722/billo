import uuid

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install", "billo")
class TestBilloCatalog(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.manager = new_test_user(
            cls.env, login="billo_cat_manager", groups="billo_core.group_billo_branch_manager",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.cashier = new_test_user(
            cls.env, login="billo_cat_cashier", groups="billo_core.group_billo_cashier",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.categ = cls.env["product.category"].create({"name": "Tagliklar"})

    def catalog(self, user):
        return self.env["billo.catalog"].with_user(user).with_context(allowed_company_ids=[self.company.id])

    def test_quick_create_keeps_barcode_text(self):
        result = self.catalog(self.manager).quick_create({
            "name": "Taglik M 40",
            "barcode": "  0004600123456 ",
            "list_price": 125000,
            "standard_price": 90000,
            "categ_id": self.categ.id,
            "billo_mxik_code": "03401001001000000",
            "billo_package_code": "1503574",
        }, request_key=str(uuid.uuid4()))
        product = self.env["product.product"].browse(result["product"]["id"])
        self.assertEqual(product.barcode, "0004600123456")
        self.assertEqual(product.lst_price, 125000)
        self.assertEqual(product.standard_price, 90000)
        self.assertTrue(product.is_storable)
        self.assertEqual(product.billo_mxik_code, "03401001001000000")
        self.assertEqual(result["product"]["standard_price"], 90000)

    def test_numeric_barcode_is_refused(self):
        with self.assertRaises(ValidationError):
            self.catalog(self.manager).quick_create({"name": "X", "barcode": 4600123456})

    def test_same_request_key_returns_same_product(self):
        key = str(uuid.uuid4())
        first = self.catalog(self.manager).quick_create({"name": "Bo'tqa 200 g"}, request_key=key)
        second = self.catalog(self.manager).quick_create({"name": "Bo'tqa 200 g"}, request_key=key)
        self.assertFalse(first["duplicate_request"])
        self.assertTrue(second["duplicate_request"])
        self.assertEqual(first["product"]["id"], second["product"]["id"])
        self.assertEqual(self.env["product.template"].search_count([("name", "=", "Bo'tqa 200 g")]), 1)

    def test_duplicate_barcode_is_refused(self):
        self.catalog(self.manager).quick_create({"name": "A", "barcode": "0478000000017"})
        with self.assertRaises(ValidationError):
            self.catalog(self.manager).quick_create({"name": "B", "barcode": "0478000000017"})
        # also against archived products
        product = self.env["product.product"].search([("barcode", "=", "0478000000017")])
        # write() instead of action_archive(): Odoo refuses action_archive()
        # while any cash desk session of the database is open.
        product.product_tmpl_id.write({"active": False})
        with self.assertRaises(ValidationError):
            self.catalog(self.manager).quick_create({"name": "C", "barcode": "0478000000017"})

    @mute_logger("odoo.sql_db")
    def test_database_unique_index(self):
        """The unique index protects even code paths that skip Billo checks."""
        self.env["product.product"].create({"name": "Direct 1", "barcode": "BILLO-UNIQ-1"})
        with self.assertRaises(Exception), self.env.cr.savepoint():
            self.env["product.product"].with_context(skip_preprocess_gs1=True).create(
                {"name": "Direct 2", "barcode": "BILLO-UNIQ-1"})
            self.env.flush_all()

    def test_cashier_cannot_create_or_see_cost(self):
        options = self.catalog(self.cashier).get_form_options()
        self.assertFalse(options["can_create"])
        self.assertFalse(options["can_see_cost"])
        with self.assertRaises(AccessError):
            self.catalog(self.cashier).quick_create({"name": "Nope"})
        self.catalog(self.manager).quick_create({"name": "Visible", "barcode": "VIS-1", "standard_price": 10})
        records = self.catalog(self.cashier).search_products(query="VIS-1")["records"]
        self.assertEqual(len(records), 1)
        self.assertNotIn("standard_price", records[0])
        with self.assertRaises(AccessError):
            self.catalog(self.manager).with_user(self.cashier).update_product(records[0]["id"], {"standard_price": 1})

    def test_search_exact_barcode_first_and_paging(self):
        catalog = self.catalog(self.manager)
        for i in range(3):
            catalog.quick_create({"name": f"Paging item {i}", "barcode": f"PAGE-{i}"})
        result = catalog.search_products(query="PAGE-2")
        self.assertEqual(result["exact_id"], result["records"][0]["id"])
        result = catalog.search_products(query="Paging item", limit=2)
        self.assertEqual(result["total"], 3)
        self.assertEqual(len(result["records"]), 2)
        result = catalog.search_products(query="Paging item", limit=2, offset=2)
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(catalog.search_products(limit=10000)["limit"], 200)

    def test_update_and_archive(self):
        if "pos.session" in self.env:
            # With billo_pos, archiving is refused during an open shift (tested
            # there); close shifts left open in the database, rolled back after.
            self.env["pos.session"].sudo().search([("state", "!=", "closed")]).write({"state": "closed"})
        catalog = self.catalog(self.manager)
        product_id = catalog.quick_create({"name": "Old name", "barcode": "UPD-1"})["product"]["id"]
        catalog.quick_create({"name": "Other", "barcode": "UPD-2"})
        info = catalog.update_product(product_id, {"name": "New name", "list_price": 5000, "barcode": "UPD-3"})
        self.assertEqual(info["name"], "New name")
        self.assertEqual(info["barcode"], "UPD-3")
        with self.assertRaises(ValidationError):
            catalog.update_product(product_id, {"barcode": "UPD-2"})
        with self.assertRaises(ValidationError):
            catalog.update_product(product_id, {"name": "  "})
        with self.assertRaises(ValidationError):
            catalog.update_product(product_id, {"list_price": -1})
        with self.assertRaises(ValidationError):
            catalog.update_product(product_id, {"company_id": 1})
        catalog.set_active([product_id], False)
        self.assertFalse(catalog.search_products(query="UPD-3")["records"])
        self.assertEqual(len(catalog.search_products(query="UPD-3", archived=True)["records"]), 1)
        catalog.set_active([product_id], True)
        self.assertEqual(len(catalog.search_products(query="UPD-3")["records"]), 1)

    def test_variant_attributes_seeded(self):
        size = self.env.ref("billo_product.attribute_diaper_size")
        self.assertEqual(size.create_variant, "always")
        self.assertGreaterEqual(len(size.value_ids), 6)
        self.assertTrue(self.manager.has_group("product.group_product_variant"))


@tagged("post_install", "-at_install", "billo")
class TestBilloProductImport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.manager = new_test_user(
            cls.env, login="billo_imp_manager", groups="billo_core.group_billo_branch_manager",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.cashier = new_test_user(
            cls.env, login="billo_imp_cashier", groups="billo_core.group_billo_cashier",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.categ = cls.env["product.category"].create({"name": "Bolalar kremi"})
        cls.existing = cls.env["product.product"].create({
            "name": "Krem 50 ml", "barcode": "0004600000011", "list_price": 10000, "is_storable": True,
        })

    def catalog(self, user):
        return self.env["billo.catalog"].with_user(user).with_context(allowed_company_ids=[self.company.id])

    @staticmethod
    def csv_file(text):
        import base64
        return base64.b64encode(text.encode("utf-8-sig")).decode()

    def test_preview_then_import(self):
        content = self.csv_file(
            "Nomi;Shtrix-kod;Narx;Kategoriya;Mxik\n"
            "Krem 100 ml;0004600000028;25 000;Bolalar kremi;03401001001000000\n"
            ";0004600000011;12500,50;;\n"
            "Krem 200 ml;0004600000028;30000;;\n"
            "Krem X;;-5;;\n"
            "Krem Y;;100;Yo'q kategoriya;\n"
        )
        cat = self.catalog(self.manager)
        preview = cat.import_products("mahsulotlar.csv", content, dry_run=True)
        self.assertEqual(preview["summary"], {"create": 1, "update": 1, "error": 3})
        self.assertEqual(preview["rows"][0]["action"], "error", "errors are listed first")
        self.assertFalse(self.env["product.product"].search([("barcode", "=", "0004600000028")]))
        with self.assertRaises(ValidationError):
            cat.import_products("mahsulotlar.csv", content, dry_run=False, request_key=str(uuid.uuid4()))

        key = str(uuid.uuid4())
        result = cat.import_products("mahsulotlar.csv", content, dry_run=False, skip_errors=True, request_key=key)
        self.assertTrue(result["done"])
        self.assertEqual(result["summary"]["imported"], 2)
        created = self.env["product.product"].search([("barcode", "=", "0004600000028")])
        self.assertEqual(created.name, "Krem 100 ml")
        self.assertEqual(created.lst_price, 25000)
        self.assertEqual(created.categ_id, self.categ)
        self.assertEqual(created.billo_mxik_code, "03401001001000000")
        self.assertEqual(self.existing.lst_price, 12500.5)
        self.assertEqual(self.existing.name, "Krem 50 ml", "empty cells do not clear values")
        # repeated request: nothing created twice
        again = cat.import_products("mahsulotlar.csv", content, dry_run=False, skip_errors=True, request_key=key)
        self.assertTrue(again["duplicate_request"])
        self.assertEqual(self.env["product.product"].search_count([("barcode", "=", "0004600000028")]), 1)

    def test_import_checks(self):
        cat = self.catalog(self.manager)
        with self.assertRaises(ValidationError):
            cat.import_products("x.pdf", self.csv_file("a"), dry_run=True)
        with self.assertRaises(ValidationError):
            cat.import_products("x.csv", self.csv_file("foo;bar\n1;2\n"), dry_run=True)
        with self.assertRaises(ValidationError):
            cat.import_products("x.csv", "not base64!", dry_run=True)
        with self.assertRaises(AccessError):
            self.catalog(self.cashier).import_products("x.csv", self.csv_file("Name\nA\n"), dry_run=True)

    def test_xlsx(self):
        import base64
        import io
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl is not installed")
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.append(["Name", "Barcode", "Price"])
        sheet.append(["Bo'tqa 200 g", 4600000035, 18000])
        buffer = io.BytesIO()
        book.save(buffer)
        content = base64.b64encode(buffer.getvalue()).decode()
        result = self.catalog(self.manager).import_products("list.xlsx", content, dry_run=False,
                                                            request_key=str(uuid.uuid4()))
        self.assertEqual(result["summary"]["imported"], 1)
        product = self.env["product.product"].search([("barcode", "=", "4600000035")])
        self.assertEqual(product.lst_price, 18000)


@tagged("post_install", "-at_install", "billo")
class TestBilloCategories(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.manager = new_test_user(
            cls.env, login="billo_categ_manager", groups="billo_core.group_billo_branch_manager",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.cashier = new_test_user(
            cls.env, login="billo_categ_cashier", groups="billo_core.group_billo_cashier",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )

    def catalog(self, user):
        return self.env["billo.catalog"].with_user(user).with_context(allowed_company_ids=[self.company.id])

    def test_category_lifecycle(self):
        cat = self.catalog(self.manager)
        root = cat.save_category(False, " Sinov gigiyena ")
        self.assertEqual(root["name"], "Sinov gigiyena")
        child = cat.save_category(False, "Sinov tagliklar", root["id"])
        self.assertEqual(child["complete_name"], "Sinov gigiyena / Sinov tagliklar")
        with self.assertRaises(ValidationError):
            cat.save_category(False, "sinov tagliklar", root["id"])  # duplicate, case-insensitive
        with self.assertRaises(ValidationError):
            cat.save_category(root["id"], "Sinov gigiyena", child["id"])  # inside itself
        with self.assertRaises(ValidationError):
            cat.save_category(False, "  ")
        renamed = cat.save_category(child["id"], "Sinov bolalar tagliklari", root["id"])
        self.assertEqual(renamed["complete_name"], "Sinov gigiyena / Sinov bolalar tagliklari")
        listed = {c["id"]: c for c in cat.get_categories()["categories"]}
        self.assertEqual(listed[root["id"]]["child_count"], 1)
        self.env["product.template"].create({"name": "Taglik S", "categ_id": child["id"]})
        with self.assertRaises(ValidationError):
            cat.delete_category(child["id"])  # has products
        with self.assertRaises(ValidationError):
            cat.delete_category(root["id"])  # has a sub-category
        empty = cat.save_category(False, "Bo'sh")
        self.assertTrue(cat.delete_category(empty["id"]))
        self.assertFalse(self.env["product.category"].browse(empty["id"]).exists())

    def test_cashier_cannot_change_categories(self):
        self.assertFalse(self.catalog(self.cashier).get_categories()["can_edit"])
        with self.assertRaises(AccessError):
            self.catalog(self.cashier).save_category(False, "Yangi")

    def test_category_used_by_another_branch_is_kept(self):
        other = self.env["res.company"].create({"name": "Categ other branch"})
        categ = self.env["product.category"].create({"name": "Faqat boshqa filialda"})
        self.env["product.template"].create({"name": "Other branch product", "categ_id": categ.id, "company_id": other.id})
        with self.assertRaises(ValidationError):
            self.catalog(self.manager).delete_category(categ.id)
        self.assertTrue(categ.exists())
