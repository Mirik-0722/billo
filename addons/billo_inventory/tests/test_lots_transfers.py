import datetime
import uuid

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloLotsTransfers(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Lots A"})
        cls.company_b = cls.env["res.company"].create({"name": "Lots B"})
        cls.wh_a = cls.env["stock.warehouse"].search([("company_id", "=", cls.company_a.id)], limit=1)
        cls.wh_b = cls.env["stock.warehouse"].search([("company_id", "=", cls.company_b.id)], limit=1)
        cls.wh_a2 = cls.env["stock.warehouse"].create({"name": "Lots A2", "code": "LA2", "company_id": cls.company_a.id})
        both = [cls.company_a.id, cls.company_b.id]
        cls.store_a = new_test_user(cls.env, login="billo_lot_store_a", groups="billo_core.group_billo_storekeeper",
                                    company_id=cls.company_a.id, company_ids=[cls.company_a.id])
        cls.store_b = new_test_user(cls.env, login="billo_lot_store_b", groups="billo_core.group_billo_storekeeper",
                                    company_id=cls.company_b.id, company_ids=[cls.company_b.id])
        cls.accountant = new_test_user(cls.env, login="billo_lot_accountant", groups="billo_core.group_billo_accountant",
                                       company_id=cls.company_a.id, company_ids=both)
        cls.food = cls.env["product.product"].create({
            "name": "Bo‘tqa 200 g", "is_storable": True, "tracking": "lot", "use_expiration_date": True,
            "barcode": "4780000000200",
        })
        cls.diaper = cls.env["product.product"].create({"name": "Taglik M", "is_storable": True})

    def inv(self, user, company):
        return self.env["billo.inventory"].with_user(user).with_context(allowed_company_ids=[company.id])

    def qty(self, warehouse, product):
        return product.with_context(warehouse_id=warehouse.id).qty_available

    def receive(self, lines, warehouse=None, user=None):
        return self.inv(user or self.store_a, self.company_a).create_receipt(
            (warehouse or self.wh_a).id, lines, request_key=str(uuid.uuid4()))

    # ------------------------------------------------------------------ lots
    def test_receipt_needs_lot_and_expiry(self):
        with self.assertRaises(ValidationError):
            self.receive([{"product_id": self.food.id, "qty": 5}])
        with self.assertRaises(ValidationError):
            self.receive([{"product_id": self.food.id, "qty": 5, "lot_name": "L1"}])
        result = self.receive([
            {"product_id": self.food.id, "qty": 5, "lot_name": "L1", "expiration_date": "2030-01-31"},
            {"product_id": self.food.id, "qty": 3, "lot_name": "L2", "expiration_date": "2030-06-30"},
            {"product_id": self.diaper.id, "qty": 10, "lot_name": "ignored"},
        ])
        self.assertEqual(result["state"], "done")
        self.assertEqual(self.qty(self.wh_a, self.food), 8)
        lot = self.env["stock.lot"].search([("product_id", "=", self.food.id), ("name", "=", "L1")])
        self.assertEqual(lot.expiration_date.date(), datetime.date(2030, 1, 31))
        # the same lot again: reused, a different expiry date is refused
        self.receive([{"product_id": self.food.id, "qty": 2, "lot_name": "L1", "expiration_date": "2030-01-31"}])
        self.assertEqual(self.env["stock.lot"].search_count([("product_id", "=", self.food.id), ("name", "=", "L1")]), 1)
        with self.assertRaises(ValidationError):
            self.receive([{"product_id": self.food.id, "qty": 2, "lot_name": "L1", "expiration_date": "2031-01-31"}])

    def test_lots_list_shows_expired_and_near(self):
        today = fields.Date.today()
        self.receive([
            {"product_id": self.food.id, "qty": 4, "lot_name": "OLD",
             "expiration_date": fields.Date.to_string(today - datetime.timedelta(days=2))},
            {"product_id": self.food.id, "qty": 6, "lot_name": "SOON",
             "expiration_date": fields.Date.to_string(today + datetime.timedelta(days=10))},
            {"product_id": self.food.id, "qty": 9, "lot_name": "FRESH",
             "expiration_date": fields.Date.to_string(today + datetime.timedelta(days=300))},
        ])
        api = self.inv(self.store_a, self.company_a)
        rows = api.get_lots(self.wh_a.id)["records"]
        self.assertEqual([r["lot"] for r in rows], ["OLD", "SOON", "FRESH"], "earliest expiry first (FEFO)")
        self.assertEqual({r["lot"]: r["status"] for r in rows}, {"OLD": "expired", "SOON": "near", "FRESH": "ok"})
        self.assertEqual([r["lot"] for r in api.get_lots(self.wh_a.id, lot_filter="expired")["records"]], ["OLD"])
        self.assertEqual([r["lot"] for r in api.get_lots(self.wh_a.id, lot_filter="near")["records"]], ["SOON"])
        with self.assertRaises(AccessError):
            self.inv(self.store_b, self.company_b).get_lots(self.wh_a.id)

    # ------------------------------------------------------------- transfers
    def test_internal_transfer_partial_and_shortage(self):
        """T07 (same STIR): 10 shipped, 7 received, 1 more, then the rest is a shortage."""
        self.receive([{"product_id": self.diaper.id, "qty": 20}])
        api = self.inv(self.store_a, self.company_a)
        key = str(uuid.uuid4())
        created = api.create_transfer(self.wh_a.id, self.wh_a2.id, [{"product_id": self.diaper.id, "qty": 10}],
                                      note="Haftalik", request_key=key)
        self.assertEqual(created["kind"], "internal")
        self.assertEqual(created["state"], "approved", "same legal entity: no accountant step")
        again = api.create_transfer(self.wh_a.id, self.wh_a2.id, [{"product_id": self.diaper.id, "qty": 10}],
                                    request_key=key)
        self.assertEqual(again["id"], created["id"])
        shipped = api.ship_transfer(created["id"])
        self.assertEqual(shipped["state"], "shipped")
        self.assertEqual(api.ship_transfer(created["id"])["state"], "shipped", "repeated click ships once")
        self.assertEqual(self.qty(self.wh_a, self.diaper), 10)
        self.assertEqual(self.qty(self.wh_a2, self.diaper), 0)
        transit = self.company_a.internal_transit_location_id
        self.assertEqual(self.diaper.with_context(location=transit.id).qty_available, 10, "goods in transit")
        line = shipped["lines"][0]
        with self.assertRaises(ValidationError):
            api.receive_transfer(created["id"], [{"line_id": line["id"], "qty": 11}])
        part = api.receive_transfer(created["id"], [{"line_id": line["id"], "qty": 7}], request_key=str(uuid.uuid4()))
        self.assertEqual(part["state"], "shipped")
        self.assertEqual(part["lines"][0]["received"], 7)
        self.assertEqual(part["lines"][0]["in_transit"], 3)
        self.assertEqual(self.qty(self.wh_a2, self.diaper), 7)
        done = api.receive_transfer(created["id"], [{"line_id": line["id"], "qty": 1}], close=True)
        self.assertEqual(done["state"], "done")
        self.assertTrue(done["has_shortage"])
        self.assertEqual(done["lines"][0]["received"], 8)
        self.assertEqual(done["lines"][0]["shortage"], 2)
        self.assertEqual(self.qty(self.wh_a2, self.diaper), 8)
        self.assertEqual(self.diaper.with_context(location=transit.id).qty_available, 2,
                         "the shortage stays visible in transit, it is not lost")

    def test_intercompany_transfer_needs_the_accountant(self):
        """T07 (another STIR): approval, lots kept (FEFO), stock of the other company only on receipt."""
        today = fields.Date.today()
        self.receive([
            {"product_id": self.food.id, "qty": 5, "lot_name": "LATE",
             "expiration_date": fields.Date.to_string(today + datetime.timedelta(days=200))},
            {"product_id": self.food.id, "qty": 5, "lot_name": "EARLY",
             "expiration_date": fields.Date.to_string(today + datetime.timedelta(days=60))},
        ])
        api_a = self.inv(self.store_a, self.company_a)
        created = api_a.create_transfer(self.wh_a.id, self.wh_b.id, [{"product_id": self.food.id, "qty": 6}])
        self.assertEqual(created["kind"], "intercompany")
        self.assertEqual(created["state"], "to_approve")
        with self.assertRaises(UserError):
            api_a.ship_transfer(created["id"])
        with self.assertRaises(AccessError):
            api_a.approve_transfer(created["id"])
        accountant = self.env["billo.inventory"].with_user(self.accountant).with_context(
            allowed_company_ids=[self.company_a.id, self.company_b.id])
        self.assertIn(created["id"], [t["id"] for t in accountant.get_transfers_to_approve()])
        self.assertEqual(accountant.approve_transfer(created["id"])["state"], "approved")
        shipped = api_a.ship_transfer(created["id"])
        self.assertEqual(shipped["lines"][0]["lots"], "EARLY, LATE", "5 of the earliest lot, then 1 of the next")
        out = self.env["billo.transfer"].browse(created["id"]).out_picking_id
        self.assertEqual(sum(out.move_line_ids.filtered(lambda ml: ml.lot_id.name == "EARLY").mapped("quantity")), 5)
        self.assertEqual(self.qty(self.wh_a, self.food), 4)
        self.assertEqual(self.qty(self.wh_b, self.food), 0)
        api_b = self.inv(self.store_b, self.company_b)
        with self.assertRaises(AccessError):
            self.inv(self.store_b, self.company_b).ship_transfer(created["id"])
        view = api_b.get_transfer(created["id"])
        self.assertTrue(view["can_receive"])
        self.assertFalse(view["can_ship"])
        done = api_b.receive_transfer(created["id"], [{"line_id": view["lines"][0]["id"], "qty": 6}])
        self.assertEqual(done["state"], "done")
        self.assertFalse(done["has_shortage"])
        self.assertEqual(self.qty(self.wh_b, self.food), 6)
        lots_b = api_b.get_lots(self.wh_b.id)["records"]
        self.assertEqual({r["lot"]: r["qty"] for r in lots_b}, {"EARLY": 5, "LATE": 1}, "lots and expiry travel")

    def test_transfer_needs_stock_and_access(self):
        api = self.inv(self.store_a, self.company_a)
        created = api.create_transfer(self.wh_a.id, self.wh_a2.id, [{"product_id": self.diaper.id, "qty": 5}])
        with self.assertRaises(UserError):
            api.ship_transfer(created["id"])  # nothing in stock: never negative
        with self.assertRaises(ValidationError):
            api.create_transfer(self.wh_a.id, self.wh_a.id, [{"product_id": self.diaper.id, "qty": 1}])
        with self.assertRaises(AccessError):
            self.inv(self.store_b, self.company_b).get_transfer(created["id"])
        with self.assertRaises(AccessError):
            self.inv(self.store_b, self.company_b).create_transfer(
                self.wh_a.id, self.wh_b.id, [{"product_id": self.diaper.id, "qty": 1}])
        cancelled = api.cancel_transfer(created["id"])
        self.assertEqual(cancelled["state"], "cancel")
