import json
import uuid

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloFiscal(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create({"name": "Fiscal branch B", "currency_id": cls.company_a.currency_id.id})
        companies = [cls.company_a.id, cls.company_b.id]
        cls.head = new_test_user(cls.env, login="billo_fis_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company_a.id, company_ids=companies)
        cls.cashier = new_test_user(cls.env, login="billo_fis_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company_a.id, company_ids=[cls.company_a.id])
        cls.manager = new_test_user(cls.env, login="billo_fis_manager", groups="billo_core.group_billo_branch_manager",
                                    company_id=cls.company_a.id, company_ids=[cls.company_a.id])
        cls.desks = {}
        for key, company in (("a", cls.company_a), ("b", cls.company_b)):
            warehouse = cls.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
            desk = cls.env["billo.pos"].with_user(cls.head).with_context(allowed_company_ids=companies).save_cash_desk(
                False, {"name": f"Fiscal desk {key}", "company_id": company.id, "warehouse_id": warehouse.id})
            cls.desks[key] = cls.env["pos.config"].browse(desk["id"])
        settings = cls.env["billo.fiscal.settings"].with_user(cls.head).with_context(allowed_company_ids=companies)
        settings.save_config(cls.company_a.id, {"tin": "301234567", "device_id": "FM-A", "secret": "fiscal-secret"})
        settings.save_config(cls.company_b.id, {"tin": "309876543", "device_id": "FM-B"})
        cls.config_a = cls.env["billo.fiscal.config"].search([("company_id", "=", cls.company_a.id)])
        cls.product = cls.env["product.product"].create({
            "name": "Fiskal taglik", "type": "consu", "list_price": 100000, "available_in_pos": True,
            "taxes_id": [(5, 0, 0)], "company_id": False,
            "billo_mxik_code": "03304001001000000", "billo_package_code": "1500227"})

    def sell(self, key="a", total=200000, refund_of=None, cash=None):
        desk = self.desks[key]
        session = desk.current_session_id or self.env["pos.session"].create({"config_id": desk.id, "user_id": self.cashier.id})
        methods = desk.payment_method_ids
        cash_method = methods.filtered("is_cash_count")[:1]
        card_method = methods.filtered(lambda m: self.env["billo.pos"]._is_card_method(m))[:1]
        sign = -1 if refund_of else 1
        line = {"product_id": self.product.id, "qty": sign * (total / 100000), "price_unit": 100000,
                "price_subtotal": sign * total, "price_subtotal_incl": sign * total}
        if refund_of:
            line["refunded_orderline_id"] = refund_of.lines[0].id
        order = self.env["pos.order"].create({
            "session_id": session.id, "lines": [(0, 0, line)], "amount_total": sign * total, "amount_tax": 0,
            "amount_paid": 0, "amount_return": 0, "uuid": str(uuid.uuid4()),
        })
        cash = total if cash is None else cash
        if cash:
            order.add_payment({"pos_order_id": order.id, "amount": sign * cash, "payment_method_id": cash_method.id})
        if total - cash:
            order.add_payment({"pos_order_id": order.id, "amount": sign * (total - cash), "payment_method_id": card_method.id})
        order._process_saved_order(False)
        return order

    def doc(self, order):
        return self.env["billo.fiscal.document"].search([("order_id", "=", order.id)])

    def process(self, docs):
        docs._process()
        return docs

    # ---------------------------------------------------------------- acceptance
    def test_sale_is_registered_once(self):
        order = self.sell(total=200000, cash=50000)
        doc = self.doc(order)
        self.assertEqual(len(doc), 1)
        self.assertEqual(doc.state, "queued")
        self.process(doc)
        self.assertEqual(doc.state, "registered")
        self.assertTrue(doc.fiscal_sign.startswith("TEST-"), "DEMO never makes a real-looking sign")
        self.assertFalse(doc.qr_url, "DEMO makes no QR")
        payload = json.loads(doc.payload)
        self.assertEqual(payload["total"], 200000, "fiscal total equals the POS total")
        self.assertEqual(payload["payments"], {"cash": 50000, "card": 150000, "bonus": 0, "other": 0})
        self.assertEqual(payload["items"][0]["mxik"], "03304001001000000")
        self.assertEqual(payload["tin"], "301234567")
        # a second request for the same sale: no second document
        again = self.env["billo.fiscal.document"]._enqueue(order)
        self.assertEqual(again, doc)
        order._process_saved_order(False)
        self.assertEqual(self.env["billo.fiscal.document"].search_count([("order_uuid", "=", order.uuid)]), 1)
        self.process(doc)
        self.assertEqual(doc.log.count("registered"), 1, "a registered document is not sent again")

    def test_each_branch_uses_its_stir(self):
        doc_b = self.process(self.doc(self.sell("b")))
        self.assertEqual(doc_b.tin, "309876543")
        self.assertEqual(doc_b.terminal_id, "FM-B")
        doc_a = self.process(self.doc(self.sell("a")))
        self.assertEqual(doc_a.tin, "301234567")

    def test_lost_answer_asks_status_first(self):
        self.config_a.demo_scenario = "timeout_registered"
        doc = self.doc(self.sell())
        self.process(doc)
        self.assertEqual(doc.state, "unknown")
        self.process(doc)
        self.assertEqual(doc.state, "registered")
        self.assertIn("found by the status query", doc.log)
        self.assertEqual(doc.log.count("sending again"), 0, "registered by the provider: not sent twice")

    def test_lost_and_not_registered_is_sent_again(self):
        self.config_a.demo_scenario = "timeout_lost"
        doc = self.doc(self.sell())
        self.process(doc)
        self.assertEqual(doc.state, "unknown")
        self.process(doc)
        self.assertEqual(doc.state, "registered")
        self.assertIn("sending again", doc.log)

    def test_refused_and_bad_data_stop_for_attention(self):
        self.config_a.demo_scenario = "reject"
        doc = self.process(self.doc(self.sell()))
        self.assertEqual(doc.state, "failed")
        self.config_a.demo_scenario = "ok"
        with self.assertRaises(AccessError):
            self.env["billo.fiscal.document"].with_user(self.cashier).retry(doc.id)
        self.env["billo.fiscal.document"].with_user(self.manager).retry(doc.id)
        self.assertEqual(doc.state, "registered")
        # missing MXIK: the sale is saved, the document waits for the data
        self.product.billo_mxik_code = "123"
        order = self.sell()
        self.assertEqual(order.state, "paid")
        doc2 = self.process(self.doc(order))
        self.assertEqual(doc2.state, "failed")
        self.assertIn("MXIK", doc2.error)

    def test_partial_and_full_refund(self):
        sale = self.sell(total=300000)
        sale_doc = self.process(self.doc(sale))
        partial = self.sell(total=100000, refund_of=sale)
        partial_doc = self.doc(partial)
        self.assertEqual(partial_doc.kind, "refund")
        self.assertEqual(partial_doc.origin_id, sale_doc)
        self.process(partial_doc)
        self.assertEqual(partial_doc.state, "registered")
        payload = json.loads(partial_doc.payload)
        self.assertEqual(payload["kind"], "refund")
        self.assertEqual(payload["origin"]["fiscal_sign"], sale_doc.fiscal_sign)
        self.assertEqual(payload["total"], 100000)
        rest = self.process(self.doc(self.sell(total=200000, refund_of=sale)))
        self.assertEqual(rest.state, "registered")

    def test_refund_waits_for_the_sale_document(self):
        sale = self.sell()
        refund_doc = self.doc(self.sell(total=100000, refund_of=sale))
        self.process(refund_doc)
        self.assertEqual(refund_doc.state, "error", "waits while the sale is not registered")
        self.process(self.doc(sale))
        refund_doc._post({"next_try": False})
        self.process(refund_doc)
        self.assertEqual(refund_doc.state, "registered")

    def test_receipt_and_rights(self):
        order = self.sell()
        doc = self.process(self.doc(order))
        status = self.env["billo.fiscal.document"].with_user(self.cashier).pos_status([order.uuid])
        fiscal = status[order.uuid]
        self.assertEqual(fiscal["state"], "registered")
        self.assertTrue(fiscal["test"])
        self.assertIn(doc.fiscal_sign, json.dumps(fiscal))
        with self.assertRaises(UserError):
            doc.write({"fiscal_sign": "X"})
        with self.assertRaises(UserError):
            doc.unlink()
        settings = self.env["billo.fiscal.settings"].with_user(self.head).get_settings()
        self.assertNotIn("fiscal-secret", json.dumps(settings))
        with self.assertRaises(AccessError):
            self.env["billo.fiscal.settings"].with_user(self.cashier).get_settings()

    def test_production_needs_approval(self):
        with self.assertRaises(ValidationError):
            self.config_a.test_mode = False
        with self.assertRaises(ValidationError):
            self.config_a.tin = "12"

    def test_shift_checks(self):
        order = self.sell(total=120000)
        checks = self.env["billo.pos"].with_user(self.cashier).shift_checks(self.desks["a"].id)
        fiscal = next(c for c in checks if c["key"] == "fiscal")
        self.assertFalse(fiscal["ok"], "a waiting document is reported")
        self.process(self.doc(order))
        checks = self.env["billo.pos"].with_user(self.cashier).shift_checks(self.desks["a"].id)
        fiscal = next(c for c in checks if c["key"] == "fiscal")
        self.assertTrue(fiscal["ok"])
        self.assertEqual(fiscal["pos"], fiscal["other"])
