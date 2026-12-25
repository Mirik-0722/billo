import json
import uuid

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloKitchen(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.head = new_test_user(cls.env, login="billo_kds_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        cls.cashier = new_test_user(cls.env, login="billo_kds_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        desks = cls.env["billo.pos"].with_user(cls.head).with_context(allowed_company_ids=[cls.company.id])
        cls.food = cls.env["pos.config"].browse(desks.save_cash_desk(
            False, {"name": "Kitchen food desk", "company_id": cls.company.id, "warehouse_id": warehouse.id,
                    "mode": "food"})["id"])
        cls.shop = cls.env["pos.config"].browse(desks.save_cash_desk(
            False, {"name": "Kitchen shop desk", "company_id": cls.company.id, "warehouse_id": warehouse.id})["id"])
        cls.dish = cls.env["product.product"].create({
            "name": "Kitchen lavash", "type": "consu", "list_price": 30000, "available_in_pos": True,
            "taxes_id": [(5, 0, 0)], "company_id": False})
        cls.kitchen = cls.env["billo.kitchen"]
        cls.links = cls.kitchen.with_user(cls.head).get_screens()

    def sale(self, config, qty=2, order_type="takeaway"):
        session = self.env["pos.session"].search([("config_id", "=", config.id), ("state", "!=", "closed")], limit=1) \
            or self.env["pos.session"].create({"config_id": config.id, "user_id": self.head.id})
        total = 30000 * qty
        order = self.env["pos.order"].create({
            "session_id": session.id, "amount_total": total, "amount_tax": 0, "amount_paid": 0, "amount_return": 0,
            "uuid": str(uuid.uuid4()), "billo_order_type": order_type if config.billo_mode == "food" else False,
            "lines": [(0, 0, {"product_id": self.dish.id, "qty": qty, "price_unit": 30000,
                              "price_subtotal": total, "price_subtotal_incl": total, "customer_note": "achchiqsiz"})],
        })
        order.add_payment({"pos_order_id": order.id, "amount": total,
                           "payment_method_id": config.payment_method_ids.filtered("is_cash_count")[:1].id})
        order._process_saved_order(False)
        return order

    def link(self, kind):
        row = next(r for r in self.links if r["company_id"] == self.company.id)
        return row[f"{kind}_path"]

    def test_paid_food_order_goes_through_the_kitchen(self):
        order = self.sale(self.food)
        self.assertEqual(order.billo_kitchen_state, "new")
        self.assertFalse(self.sale(self.shop).billo_kitchen_state, "a shop sale is not a kitchen ticket")
        data = self.kitchen._kitchen_data(self.company)
        ticket = next(t for t in data["orders"] if t["id"] == order.id)
        self.assertEqual(ticket["state"], "new")
        self.assertEqual(ticket["type"], "takeaway")
        self.assertEqual(ticket["lines"], [{"qty": 2, "name": order.lines.full_product_name or self.dish.display_name,
                                            "note": "achchiqsiz"}])
        self.assertEqual(len(ticket["number"]), 3)
        self.assertNotIn("partner", json.dumps(data), "no customer data on the screen")
        board = self.kitchen._board_data(self.company)
        self.assertIn(ticket["number"], board["cooking"])
        with self.assertRaises(ValidationError, msg="a new ticket cannot be handed over"):
            self.kitchen._set_state(self.company, order.id, "served")
        self.kitchen._set_state(self.company, order.id, "cooking")
        self.kitchen._set_state(self.company, order.id, "ready")
        board = self.kitchen._board_data(self.company)
        self.assertIn(ticket["number"], board["ready"])
        self.assertNotIn(ticket["number"], board["cooking"])
        self.kitchen._set_state(self.company, order.id, "cooking")  # a wrong tap is taken back
        self.kitchen._set_state(self.company, order.id, "ready")
        data = self.kitchen._set_state(self.company, order.id, "served")
        self.assertNotIn(order.id, [t["id"] for t in data["orders"]])
        self.assertEqual(order.billo_kitchen_state, "served")
        with self.assertRaises(ValidationError):
            self.kitchen._set_state(self.company, order.id, "ready")

    def test_closed_day_and_refunds_leave_the_screens(self):
        order = self.sale(self.food)
        refund = order._refund()
        refund._billo_kitchen_enter()
        self.assertFalse(refund.billo_kitchen_state, "a refund is not cooked")
        order.session_id.write({"state": "closed"})
        self.assertNotIn(order.id, [t["id"] for t in self.kitchen._kitchen_data(self.company)["orders"]])

    def test_links_are_for_managers_and_can_be_replaced(self):
        with self.assertRaises(AccessError):
            self.kitchen.with_user(self.cashier).get_screens()
        with self.assertRaises(AccessError):
            self.kitchen.with_user(self.cashier).reset_links(self.company.id)
        old = self.link("kitchen")
        again = self.kitchen.with_user(self.head).get_screens()
        self.assertEqual(next(r for r in again if r["company_id"] == self.company.id)["kitchen_path"], old,
                         "the links are stable until they are replaced")
        fresh = self.kitchen.with_user(self.head).reset_links(self.company.id)
        self.assertNotEqual(fresh["kitchen_path"], old)
        self.assertEqual(self.url_open(old).status_code, 404, "the old link stops working")
        self.assertEqual(self.url_open(fresh["kitchen_path"]).status_code, 200)

    def test_screens_open_by_the_secret_link_only(self):
        order = self.sale(self.food)
        kitchen, board = self.link("kitchen"), self.link("board")
        page = self.url_open(kitchen)
        self.assertEqual(page.status_code, 200)
        self.assertIn("billo-kds", page.text)
        self.assertEqual(page.headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("billo-board", self.url_open(board).text)
        base = kitchen.split("?")[0]
        data = self.url_open(base + "/data").json()
        self.assertIn(order.id, [t["id"] for t in data["orders"]])
        moved = self.opener.post(self.base_url() + base + "/set", data=json.dumps({"order_id": order.id, "state": "cooking"}),
                                 headers={"Content-Type": "application/json"})
        self.assertEqual(moved.status_code, 200)
        order.invalidate_recordset()
        self.assertEqual(order.billo_kitchen_state, "cooking")
        again = self.opener.post(self.base_url() + base + "/set", data=json.dumps({"order_id": order.id, "state": "cooking"}),
                                 headers={"Content-Type": "application/json"})
        self.assertEqual(again.status_code, 409, "a stale tap is refused and the screen gets fresh data")
        self.assertIn("orders", again.json())
        board_base = board.split("?")[0]
        self.assertEqual(set(self.url_open(board_base + "/data").json()), {"cooking", "ready"})
        # The board link cannot move tickets and a wrong key opens nothing.
        self.assertEqual(self.opener.post(self.base_url() + board_base + "/set", data="{}").status_code, 404)
        self.assertEqual(self.url_open("/billo/kitchen/" + "x" * 32).status_code, 404)
        self.assertEqual(self.url_open("/billo/kitchen/" + board_base.rsplit("/", 1)[1]).status_code, 404,
                         "the board key does not open the kitchen")

    def test_cashier_sees_the_orders_and_hands_them_over(self):
        order = self.sale(self.food)
        desk = self.kitchen.with_user(self.cashier)
        self.assertEqual(desk.get_desk_orders(self.food.id, True), {"ready": 0, "active": 1})
        data = desk.get_desk_orders(self.food.id)
        self.assertEqual([(o["id"], o["state"]) for o in data["orders"]], [(order.id, "new")])
        self.assertEqual(data["orders"][0]["lines"][0]["note"], "achchiqsiz", "the note of the dish reaches the kitchen")
        with self.assertRaises(ValidationError, msg="the cash desk moves forward only"):
            desk.set_desk_state(self.food.id, order.id, "cooking")
        with self.assertRaises(ValidationError, msg="not ready yet"):
            desk.set_desk_state(self.food.id, order.id, "served")
        last = self.env["bus.bus"].sudo().search([], order="id desc", limit=1).id or 0
        data = desk.set_desk_state(self.food.id, order.id, "ready")
        self.assertEqual((data["ready"], data["active"], order.billo_kitchen_state), (1, 1, "ready"))
        # The open fast-food cash desks hear about it at once, with the new counters.
        self.env.cr.precommit.run()
        live = self.env["bus.bus"].sudo().search([("id", ">", last), ("message", "like", "BILLO_KITCHEN")])
        self.assertEqual(len(live), 1, "one message for the one open fast-food cash desk")
        payload = json.loads(live.message)["payload"]
        self.assertEqual((payload["ready"], payload["active"]), (1, 1))
        data = desk.set_desk_state(self.food.id, order.id, "served")
        self.assertEqual((data["active"], order.billo_kitchen_state), (0, "served"))
        with self.assertRaises(ValidationError, msg="already handed over"):
            desk.set_desk_state(self.food.id, order.id, "served")
        with self.assertRaises(AccessError, msg="a shop cash desk has no kitchen"):
            desk.get_desk_orders(self.shop.id)
        stranger = new_test_user(self.env, login="billo_kds_stock", groups="billo_core.group_billo_storekeeper",
                                 company_id=self.company.id, company_ids=[self.company.id])
        with self.assertRaises(AccessError):
            self.kitchen.with_user(stranger).get_desk_orders(self.food.id)
