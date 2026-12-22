import uuid

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloInventory(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Inventory A"})
        cls.company_b = cls.env["res.company"].create({"name": "Inventory B"})
        cls.wh_a = cls.env["stock.warehouse"].search([("company_id", "=", cls.company_a.id)], limit=1)
        cls.wh_b = cls.env["stock.warehouse"].search([("company_id", "=", cls.company_b.id)], limit=1)
        cls.store = new_test_user(
            cls.env, login="billo_inv_store", groups="billo_core.group_billo_storekeeper",
            company_id=cls.company_a.id, company_ids=[cls.company_a.id],
        )
        cls.manager = new_test_user(
            cls.env, login="billo_inv_manager", groups="billo_core.group_billo_branch_manager",
            company_id=cls.company_a.id, company_ids=[cls.company_a.id],
        )
        cls.product = cls.env["product.product"].create({
            "name": "Taglik L 60", "is_storable": True, "barcode": "0000000000600",
        })
        cls.service = cls.env["product.product"].create({"name": "Delivery fee", "type": "service"})

    def inv(self, user):
        return self.env["billo.inventory"].with_user(user).with_context(allowed_company_ids=[self.company_a.id])

    def qty(self, warehouse, product=None):
        product = product or self.product
        return product.with_context(warehouse_id=warehouse.id).qty_available

    def test_receipt_100_units(self):
        """T05: 100 units received are in the right warehouse after reload."""
        key = str(uuid.uuid4())
        result = self.inv(self.store).create_receipt(
            self.wh_a.id, [{"product_id": self.product.id, "qty": 60}, {"product_id": self.product.id, "qty": 40}],
            note="Supplier invoice 15", request_key=key,
        )
        self.assertEqual(result["state"], "done")
        picking = self.env["stock.picking"].browse(result["id"])
        self.assertEqual(picking.user_id, self.store)
        self.assertEqual(len(picking.move_ids), 1, "repeated products are merged into one line")
        self.assertIn("Supplier invoice 15", picking.note)
        self.assertEqual(self.qty(self.wh_a), 100)
        self.assertEqual(self.qty(self.wh_b), 0, "other company stock is untouched")
        # same request again: same document, stock unchanged
        again = self.inv(self.store).create_receipt(
            self.wh_a.id, [{"product_id": self.product.id, "qty": 100}], request_key=key)
        self.assertEqual(again["id"], result["id"])
        self.assertTrue(again["duplicate_request"])
        self.assertEqual(self.qty(self.wh_a), 100)
        stock = self.inv(self.store).get_stock(self.wh_a.id, query="0000000000600")
        self.assertEqual(stock["records"][0]["on_hand"], 100)
        self.assertEqual(stock["records"][0]["free"], 100)
        documents = self.inv(self.store).get_documents(self.wh_a.id, kind="incoming")
        self.assertEqual(documents["records"][0]["id"], result["id"])
        # document detail opens inside Billo (no Odoo form)
        doc = self.inv(self.store).get_document(result["id"])
        self.assertEqual(doc["lines"][0]["quantity"], 100)
        self.assertEqual(doc["lines"][0]["barcode"], "0000000000600")
        self.assertEqual(doc["warehouse"], self.wh_a.name)
        with self.assertRaises(ValidationError):
            self.inv(self.store).get_document("x")
        other = self.env["billo.inventory"].with_context(allowed_company_ids=[self.company_b.id])
        with self.assertRaises(AccessError):
            other.get_document(result["id"])

    def test_receipt_validation(self):
        inv = self.inv(self.store)
        with self.assertRaises(ValidationError):
            inv.create_receipt(self.wh_a.id, [])
        with self.assertRaises(ValidationError):
            inv.create_receipt(self.wh_a.id, [{"product_id": self.product.id, "qty": 0}])
        with self.assertRaises(ValidationError):
            inv.create_receipt(self.wh_a.id, [{"product_id": self.product.id, "qty": -3}])
        with self.assertRaises(ValidationError):
            inv.create_receipt(self.wh_a.id, [{"product_id": self.service.id, "qty": 1}])
        with self.assertRaises(ValidationError):
            inv.create_receipt(self.wh_a.id, [{"product_id": 999999999, "qty": 1}])

    def test_foreign_warehouse_is_refused(self):
        with self.assertRaises(AccessError):
            self.inv(self.store).create_receipt(self.wh_b.id, [{"product_id": self.product.id, "qty": 1}])
        with self.assertRaises(AccessError):
            self.inv(self.store).get_stock(self.wh_b.id)

    def test_initial_stock_once(self):
        with self.assertRaises(AccessError):
            self.inv(self.store).set_initial_stock(self.wh_a.id, [{"product_id": self.product.id, "qty": 7}])
        key = str(uuid.uuid4())
        self.inv(self.manager).set_initial_stock(
            self.wh_a.id, [{"product_id": self.product.id, "qty": 7}], reason="Opening 2026", request_key=key)
        self.assertEqual(self.qty(self.wh_a), 7)
        again = self.inv(self.manager).set_initial_stock(
            self.wh_a.id, [{"product_id": self.product.id, "qty": 7}], request_key=key)
        self.assertTrue(again["duplicate_request"])
        self.assertEqual(self.qty(self.wh_a), 7)
        # a second opening balance for the same product is refused
        with self.assertRaises(ValidationError):
            self.inv(self.manager).set_initial_stock(self.wh_a.id, [{"product_id": self.product.id, "qty": 7}])
        history = self.inv(self.manager).get_adjustments(self.wh_a.id)
        self.assertEqual(history["records"][0]["qty"], 7)
        self.assertEqual(history["records"][0]["reason"], "Opening 2026")

    def test_low_stock_filter(self):
        self.inv(self.manager).set_initial_stock(self.wh_a.id, [{"product_id": self.product.id, "qty": 3}])
        low = self.inv(self.store).get_stock(self.wh_a.id, only_low=True)
        self.assertIn(self.product.id, [r["product_id"] for r in low["records"]])

    def test_bootstrap_features(self):
        ws = self.env["billo.workspace"].with_context(allowed_company_ids=[self.company_a.id])
        features = ws.with_user(self.store).get_bootstrap()["features"]
        self.assertTrue(features["receipts"])
        self.assertFalse(features["inventory_adjust"])
        self.assertTrue(ws.with_user(self.manager).get_bootstrap()["features"]["inventory_adjust"])
