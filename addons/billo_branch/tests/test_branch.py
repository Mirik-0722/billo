from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloBranch(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Branch A"})
        cls.company_b = cls.env["res.company"].create({"name": "Branch B"})
        cls.wh_a = cls.env["stock.warehouse"].search([("company_id", "=", cls.company_a.id)], limit=1)
        cls.wh_b = cls.env["stock.warehouse"].search([("company_id", "=", cls.company_b.id)], limit=1)
        cls.store = new_test_user(
            cls.env, login="billo_branch_store", groups="billo_core.group_billo_storekeeper",
            company_id=cls.company_a.id, company_ids=[cls.company_a.id],
        )

    def _ws(self):
        return self.env["billo.workspace"].with_user(self.store).with_context(allowed_company_ids=[self.company_a.id])

    def test_storekeeper_gets_inventory_rights(self):
        self.assertTrue(self.store.has_group("stock.group_stock_user"))
        self.assertFalse(self.store.has_group("stock.group_stock_manager"))

    def test_bootstrap_warehouses_of_active_company(self):
        data = self._ws().get_bootstrap()
        self.assertEqual([w["id"] for w in data["warehouses"]], self.wh_a.ids)

    def test_get_warehouse_checks(self):
        ws = self._ws()
        self.assertEqual(ws._billo_get_warehouse(self.wh_a.id), self.wh_a)
        with self.assertRaises(AccessError):
            ws._billo_get_warehouse(self.wh_b.id)
        with self.assertRaises(AccessError):
            ws._billo_get_warehouse(999999999)
        with self.assertRaises(ValidationError):
            ws._billo_get_warehouse("abc")
        with self.assertRaises(ValidationError):
            ws._billo_get_warehouse(False)
        self.assertFalse(ws._billo_get_warehouse(False, required=False))
