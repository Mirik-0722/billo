from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloReceipt(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other = cls.env["res.company"].create({"name": "Receipt other branch", "city": "Samarqand"})
        cls.manager = new_test_user(
            cls.env, login="billo_receipt_manager", groups="billo_core.group_billo_branch_manager",
            company_id=cls.company.id, company_ids=[cls.company.id, cls.other.id],
        )
        cls.cashier = new_test_user(
            cls.env, login="billo_receipt_cashier", groups="billo_core.group_billo_cashier",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )

    def receipt(self, user):
        return self.env["billo.receipt"].with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def test_receipt_settings(self):
        api = self.receipt(self.manager)
        data = api.get_receipts()
        self.assertEqual({r["company_id"] for r in data["receipts"]}, {self.company.id, self.other.id})
        self.assertEqual([w["value"] for w in data["widths"]], ["58", "80"])
        saved = api.save_receipt(self.company.id, {
            "shop": "BABY SHOP", "branch_line": "Toshkent, Chilonzor filiali",
            "footer": "Rahmat!", "width": "58", "show_bonus": False,
        })
        self.assertEqual(saved["width"], "58")
        self.assertEqual(self.company.billo_receipt_shop, "BABY SHOP")
        self.assertFalse(self.company.billo_receipt_show_bonus)
        self.assertFalse(self.other.billo_receipt_shop, "only the chosen branch")
        # all branches: shop/footer/width copied, branch line stays per branch
        api.save_receipt(self.company.id, {
            "shop": "BILLO", "branch_line": "Chilonzor", "footer": "", "width": "80", "show_bonus": True,
        }, True)
        self.assertEqual(self.other.billo_receipt_shop, "BILLO")
        self.assertFalse(self.other.billo_receipt_branch_line)
        self.assertEqual(self.company.billo_receipt_branch_line, "Chilonzor")
        for bad in ({"shop": ""}, {"shop": "X", "width": "100"}, {"shop": "X" * 41}):
            with self.assertRaises(ValidationError):
                api.save_receipt(self.company.id, dict({"width": "80"}, **bad))
        foreign = self.env["res.company"].create({"name": "Receipt foreign"})
        with self.assertRaises(AccessError):
            api.save_receipt(foreign.id, {"shop": "X", "width": "80"})
        with self.assertRaises(AccessError):
            self.receipt(self.cashier).get_receipts()

    def test_receipt_fields_reach_the_cash_desk(self):
        fields_list = self.env["res.company"]._load_pos_data_fields(self.env["pos.config"])
        for name in ("billo_receipt_shop", "billo_receipt_width", "billo_receipt_footer", "billo_receipt_show_bonus"):
            self.assertIn(name, fields_list)

    def test_no_archiving_during_an_open_shift(self):
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.company.id)], limit=1)
        desk = self.env["billo.pos"].with_user(self.manager).with_context(
            allowed_company_ids=[self.company.id]).save_cash_desk(
            False, {"name": "Receipt desk", "company_id": self.company.id, "warehouse_id": warehouse.id})
        product = self.env["product.product"].create({"name": "Receipt pampers", "available_in_pos": True,
                                                      "list_price": 1000, "is_storable": True})
        self.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        self.env["pos.session"].create({"config_id": desk["id"], "user_id": self.manager.id})
        head = new_test_user(self.env, login="billo_receipt_head", groups="billo_core.group_billo_network_head",
                             company_id=self.company.id, company_ids=[self.company.id])
        catalog = self.env["billo.catalog"].with_user(head)
        with self.assertRaises(UserError):
            catalog.set_active([product.id], False)
        self.assertTrue(product.active)
        self.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        catalog.set_active([product.id], False)
        self.assertFalse(product.active)


@tagged("post_install", "-at_install", "billo")
class TestBilloShiftClosing(TransactionCase):
    def _shift(self, company, login):
        import uuid
        self.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        head = new_test_user(self.env, login=login, groups="billo_core.group_billo_network_head",
                             company_id=company.id, company_ids=[company.id, self.env.company.id])
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
        desk = self.env["billo.pos"].with_user(head).with_context(allowed_company_ids=[company.id]).save_cash_desk(
            False, {"name": "Closing desk", "company_id": company.id, "warehouse_id": warehouse.id})
        self.assertTrue(company.account_default_pos_receivable_account_id)
        config = self.env["pos.config"].browse(desk["id"])
        self.assertFalse(config.payment_method_ids.filtered(lambda m: m.company_id != company), "own methods only")
        self.assertTrue(config.payment_method_ids.filtered("is_cash_count"))
        self.assertTrue(config.payment_method_ids.filtered(self.env["billo.pos"]._is_card_method))
        session = self.env["pos.session"].create({"config_id": config.id, "user_id": head.id})
        product = self.env["product.product"].create({"name": "Closing taglik", "type": "consu", "list_price": 1000,
                                                      "available_in_pos": True, "taxes_id": [(5, 0, 0)],
                                                      "company_id": False})
        order = self.env["pos.order"].create({
            "session_id": session.id, "amount_total": 1000, "amount_tax": 0, "amount_paid": 0,
            "amount_return": 0, "uuid": str(uuid.uuid4()),
            "lines": [(0, 0, {"product_id": product.id, "qty": 1, "price_unit": 1000,
                              "price_subtotal": 1000, "price_subtotal_incl": 1000})],
        })
        order.add_payment({"pos_order_id": order.id, "amount": 1000,
                           "payment_method_id": config.payment_method_ids.filtered("is_cash_count")[:1].id})
        order._process_saved_order(False)
        session.post_closing_cash_details(1000)
        result = session.close_session_from_ui()
        self.assertTrue(result.get("successful"), result)
        self.assertEqual(session.state, "closed")

    def test_a_shift_with_a_cash_sale_closes(self):
        """l10n_uz has no POS receivable account: Billo gives one, closing works."""
        self._shift(self.env.company, "billo_close_head")

    def test_a_branch_cash_desk(self):
        """A branch (child company) gets its own cash / card methods and closes its shift."""
        branch = self.env["res.company"].create({"name": "Closing branch", "parent_id": self.env.company.id})
        if not self.env["stock.warehouse"].search_count([("company_id", "=", branch.id)]):
            self.env["stock.warehouse"].create({"name": "Closing branch", "code": "CLB", "company_id": branch.id})
        self._shift(branch, "billo_close_branch_head")
