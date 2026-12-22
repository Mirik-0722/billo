from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloCashDesks(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other = cls.env["res.company"].create({"name": "Desk other branch"})
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        cls.manager = new_test_user(
            cls.env, login="billo_desk_manager", groups="billo_core.group_billo_branch_manager",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.cashier = new_test_user(
            cls.env, login="billo_desk_cashier", groups="billo_core.group_billo_cashier",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )

    def pos(self, user):
        return self.env["billo.pos"].with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def test_manager_adds_cash_desks(self):
        pos = self.pos(self.manager)
        one = pos.save_cash_desk(False, {"name": "Kassa 01", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        two = pos.save_cash_desk(False, {"name": "Kassa 02", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        configs = self.env["pos.config"].browse([one["id"], two["id"]])
        for config in configs:
            methods = config.payment_method_ids
            self.assertEqual(len(methods.filtered("is_cash_count")), 1, "own cash method per desk")
            self.assertTrue(methods.filtered(lambda m: m.journal_id.type == "bank"), "card method")
            self.assertFalse(methods.filtered(lambda m: not m.journal_id), "no pay-later method")
            self.assertEqual(config.picking_type_id.warehouse_id, self.warehouse)
        self.assertNotEqual(configs[0].payment_method_ids.filtered("is_cash_count"),
                            configs[1].payment_method_ids.filtered("is_cash_count"))
        self.assertIn(one["id"], [d["id"] for d in pos.get_cash_desks()["desks"]])
        with self.assertRaises(ValidationError):
            pos.save_cash_desk(False, {"name": "kassa 01", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        renamed = pos.save_cash_desk(one["id"], {"name": "Kassa 1", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        self.assertEqual(renamed["name"], "Kassa 1")
        # archive unassigns cashiers
        self.cashier.billo_pos_config_id = one["id"]
        self.assertFalse(pos.set_cash_desk_active(one["id"], False)["active"])
        self.assertFalse(self.cashier.billo_pos_config_id)

    def test_branch_without_warehouse(self):
        branch = self.env["res.company"].create({"name": "Desk new branch"})
        self.env["stock.warehouse"].search([("company_id", "=", branch.id)]).active = False
        head = new_test_user(self.env, login="billo_desk_head", groups="billo_core.group_billo_network_head",
                             company_id=branch.id, company_ids=[branch.id])
        desk = self.pos(head).save_cash_desk(False, {"name": "Kassa 01", "company_id": branch.id, "warehouse_id": False})
        self.assertTrue(desk["warehouse_id"])
        self.assertEqual(self.env["stock.warehouse"].browse(desk["warehouse_id"]).company_id, branch)

    def test_rights(self):
        with self.assertRaises(AccessError):
            self.pos(self.cashier).get_cash_desks()
        other_wh = self.env["stock.warehouse"].search([("company_id", "=", self.other.id)], limit=1)
        with self.assertRaises(AccessError):
            self.pos(self.manager).save_cash_desk(False, {"name": "X", "company_id": self.other.id, "warehouse_id": other_wh.id})
        with self.assertRaises(ValidationError):
            self.pos(self.manager).save_cash_desk(False, {"name": " ", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        if other_wh:
            with self.assertRaises(ValidationError):
                self.pos(self.manager).save_cash_desk(False, {"name": "X", "company_id": self.company.id, "warehouse_id": other_wh.id})
        self.assertTrue(self.cashier.has_group("point_of_sale.group_pos_user"), "cashiers can sell")

    def test_pin_goes_to_the_cash_desk(self):
        desk = self.pos(self.manager).save_cash_desk(False, {"name": "Kassa 05", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        device, _token = self.env["billo.device"].with_user(self.manager).billo_register("Kassa 05 PC", self.company.id)
        self.assertFalse(device._billo_after_pin_url(self.cashier))
        self.cashier.billo_pos_config_id = desk["id"]
        self.assertEqual(device._billo_after_pin_url(self.cashier), f"/pos/ui?config_id={desk['id']}&from_backend=1")
        # in the back office the cashier has a menu link back to the cash desk
        features = self.env["billo.workspace"].with_user(self.cashier).get_bootstrap()["features"]
        self.assertEqual(features.get("cash_desk_url"), f"/pos/ui?config_id={desk['id']}&from_backend=1")
        self.assertNotIn("cash_desk_url", self.env["billo.workspace"].with_user(self.manager).get_bootstrap()["features"])
        other_device, _token = self.env["billo.device"].sudo().billo_register("Other PC", self.other.id)
        self.assertFalse(other_device._billo_after_pin_url(self.cashier), "only on a device of the same branch")

    def test_connect_this_computer(self):
        pos = self.pos(self.manager)
        one = pos.save_cash_desk(False, {"name": "Kassa 07", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        two = pos.save_cash_desk(False, {"name": "Kassa 08", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        # a computer without a device: a new device is registered (token for the cookie)
        device, token = pos.connect_device(one["id"])
        self.assertTrue(token)
        self.assertEqual(device.pos_config_id.id, one["id"])
        self.assertEqual(device.name, "Kassa 07")
        self.assertEqual(self.env["billo.device"]._billo_from_token(token), device)
        # the cashier signs in there with the PIN and this cash desk opens
        self.assertEqual(device._billo_after_pin_url(self.cashier), f"/pos/ui?config_id={one['id']}&from_backend=1")
        # the same computer moved to another cash desk: same device, no new token
        moved, new_token = pos.connect_device(two["id"], device)
        self.assertEqual(moved, device)
        self.assertFalse(new_token)
        self.assertEqual(device._billo_after_pin_url(self.cashier), f"/pos/ui?config_id={two['id']}&from_backend=1")
        info = {c.id: pos._desk_info(c, device) for c in pos._configs(self.company)}
        self.assertTrue(info[two["id"]]["this_computer"])
        self.assertFalse(info[one["id"]]["this_computer"])
        # a branch manager signing in with a PIN goes to Billo, not to the cash screen
        manager_pin_user = new_test_user(self.env, login="billo_desk_store", groups="billo_core.group_billo_storekeeper",
                                         company_id=self.company.id, company_ids=[self.company.id])
        self.assertFalse(device._billo_after_pin_url(manager_pin_user))
        # an archived cash desk is not opened; cashiers cannot connect computers
        pos.set_cash_desk_active(two["id"], False)
        self.assertFalse(device._billo_after_pin_url(self.cashier))
        with self.assertRaises(AccessError):
            pos.connect_device(two["id"], device)
        with self.assertRaises(AccessError):
            self.pos(self.cashier).connect_device(one["id"])

    def test_pos_stock_of_the_cash_desk(self):
        desk = self.pos(self.manager).save_cash_desk(False, {"name": "Kassa 09", "company_id": self.company.id, "warehouse_id": self.warehouse.id})
        product = self.env["product.product"].create({"name": "Stock test taglik", "is_storable": True, "available_in_pos": True})
        self.env["stock.quant"]._update_available_quantity(product, self.warehouse.lot_stock_id, 84)
        stock = self.pos(self.cashier).pos_stock(desk["id"])
        self.assertEqual(stock.get(product.product_tmpl_id.id), 84)
        # another branch's cash desk: refused
        other_wh = self.env["stock.warehouse"].search([("company_id", "=", self.other.id)], limit=1)
        head = new_test_user(self.env, login="billo_desk_head2", groups="billo_core.group_billo_network_head",
                             company_id=self.other.id, company_ids=[self.other.id])
        other_desk = self.pos(head).save_cash_desk(False, {"name": "Kassa X", "company_id": self.other.id, "warehouse_id": other_wh.id})
        with self.assertRaises(AccessError):
            self.pos(self.cashier).pos_stock(other_desk["id"])
