from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloLive(TransactionCase):
    """Live updates: an open cash desk and the back office are told what
    changed (stock, products, sales, shifts), once per transaction."""

    def setUp(self):
        super().setUp()
        self.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        self.env.cr.precommit.run()  # start every test with nothing pending
        self.company = self.env.company
        self.head = new_test_user(self.env, login="billo_live_head", groups="billo_core.group_billo_network_head",
                                  company_id=self.company.id, company_ids=[self.company.id])
        self.warehouse = self.env["stock.warehouse"].search([("company_id", "=", self.company.id)], limit=1)
        self.pos = self.env["billo.pos"].with_user(self.head)
        desk = self.pos.save_cash_desk(False, {"name": "Live desk", "company_id": self.company.id,
                                               "warehouse_id": self.warehouse.id})
        self.config = self.env["pos.config"].browse(desk["id"])
        self.calls = []
        calls = self.calls

        def sendone(bus, target, notification_type, message):
            calls.append((target, notification_type, message))

        self.patch(type(self.env["bus.bus"]), "_sendone", sendone)
        self.env.cr.precommit.run()
        calls.clear()

    def sent(self):
        """What was announced since the last call: ``[(target, type, message)]``.
        (Savepoints flush the pending announcements early, so the bus is
        watched for the whole test.)"""
        self.env.cr.precommit.run()
        calls, self.calls[:] = list(self.calls), []
        return calls

    def desk_messages(self, calls):
        return [m for _target, kind, m in calls if kind == f"{self.config.access_token}-BILLO_LIVE"]

    def office_topics(self, calls):
        topics = set()
        for _target, kind, message in calls:
            if kind == "billo.live" and message["company_id"] == self.company.id:
                topics.update(message["topics"])
        return topics

    def test_open_desk_hears_about_stock_and_products(self):
        self.env["pos.session"].create({"config_id": self.config.id, "user_id": self.head.id})
        self.assertIn("shifts", self.office_topics(self.sent()))

        catalog = self.env["billo.catalog"].with_user(self.head)
        product = catalog.quick_create({"name": "Live product", "barcode": "2890000000017", "list_price": 1000})["product"]
        calls = self.sent()
        self.assertIn("products", self.office_topics(calls))
        messages = self.desk_messages(calls)
        self.assertTrue(messages)
        self.assertIn(product["template_id"], [i for m in messages for i in m["products"]])

        self.env["billo.inventory"].with_user(self.head).create_receipt(
            self.warehouse.id, [{"product_id": product["id"], "qty": 5}])
        calls = self.sent()
        self.assertIn("stock", self.office_topics(calls))
        self.assertTrue(any(m["stock"] for m in self.desk_messages(calls)))

        catalog.update_product(product["id"], {"list_price": 1500})
        messages = self.desk_messages(self.sent())
        self.assertEqual({i for m in messages for i in m["products"]}, {product["template_id"]})
        self.assertFalse(any(m["stock"] for m in messages), "a price change does not reload the stock")

    def test_closed_desk_is_not_disturbed(self):
        self.env["billo.catalog"].with_user(self.head).quick_create(
            {"name": "Quiet product", "barcode": "2890000000024", "list_price": 1000})
        calls = self.sent()
        self.assertFalse(self.desk_messages(calls), "no open shift: nothing is sent to the cash desk")
        self.assertIn("products", self.office_topics(calls), "the back office still hears it")

    def test_fallback_poll(self):
        live = self.env["billo.live"].with_user(self.head)
        first = live.pos_changes(self.config.id, False)
        self.assertEqual(first["products"], [])
        since = fields.Datetime.to_string(fields.Datetime.subtract(fields.Datetime.now(), seconds=5))
        product = self.env["billo.catalog"].with_user(self.head).quick_create(
            {"name": "Polled product", "barcode": "2890000000031", "list_price": 1000})["product"]
        self.env.flush_all()
        self.assertIn(product["template_id"], live.pos_changes(self.config.id, since)["products"])
        stranger = new_test_user(self.env, login="billo_live_stranger", groups="base.group_user")
        with self.assertRaises(AccessError):
            self.env["billo.live"].with_user(stranger).pos_changes(self.config.id, since)

    def test_kind_of_cash_desk(self):
        self.assertEqual(self.config.billo_mode, "retail")
        desk = self.pos.save_cash_desk(self.config.id, {
            "name": "Live desk", "company_id": self.company.id, "warehouse_id": self.warehouse.id, "mode": "food"})
        self.assertEqual(desk["mode"], "food")
        self.assertEqual(self.config.billo_mode, "food")
        with self.assertRaises(ValidationError):
            self.pos.save_cash_desk(self.config.id, {
                "name": "Live desk", "company_id": self.company.id, "warehouse_id": self.warehouse.id, "mode": "pizza"})
        receipts = self.env["billo.receipt"].with_user(self.head).get_receipts()["receipts"]
        self.assertTrue(next(r for r in receipts if r["company_id"] == self.company.id)["food"])
        loaded = self.env["pos.config"]._load_pos_data_fields(self.config)
        self.assertTrue(not loaded or "billo_mode" in loaded, "the cash desk knows its kind")
        self.assertIn("billo_order_type", self.env["pos.order"]._fields)
