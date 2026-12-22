import hashlib
import hmac
import json
import uuid

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

from ..models.adapters import sanitize


@tagged("post_install", "-at_install", "billo")
class TestBilloTerminal(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.company = cls.env.company
        cls.head = new_test_user(cls.env, login="billo_term_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company.id, company_ids=[cls.company.id])
        cls.cashier = new_test_user(cls.env, login="billo_term_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        cls.manager = new_test_user(cls.env, login="billo_term_manager", groups="billo_core.group_billo_branch_manager",
                                    company_id=cls.company.id, company_ids=[cls.company.id])
        warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        desk = cls.env["billo.pos"].with_user(cls.head).save_cash_desk(
            False, {"name": "Terminal desk", "company_id": cls.company.id, "warehouse_id": warehouse.id})
        cls.desk = cls.env["pos.config"].browse(desk["id"])
        cls.env["billo.terminal.settings"].with_user(cls.head).save_terminal(cls.desk.id, {
            "name": "Demo T1", "provider": "demo", "test_mode": True, "secret": "s3cret-key", "amount_unit": "tiyin"})
        cls.terminal = cls.env["billo.terminal"].search([("pos_config_id", "=", cls.desk.id)])

    def api(self, user=None):
        return self.env["billo.terminal.payment"].with_user(user or self.cashier)

    def scenario(self, name):
        self.terminal.demo_scenario = name

    def pay(self, amount=150000, order=None, op=None):
        return self.api().pay(self.desk.id, order or str(uuid.uuid4()), amount, op or str(uuid.uuid4()))

    def record(self, info):
        return self.env["billo.terminal.payment"].search([("op_id", "=", info["op_id"])])

    # ---------------------------------------------------------------- acceptance
    def test_approve(self):
        self.scenario("approve")
        info = self.pay(150000)
        self.assertEqual(info["state"], "approved")
        payment = self.record(info)
        self.assertEqual(payment.amount_minor, 15000000, "sent in tiyin")
        self.assertTrue(payment.provider_tx_id)
        self.assertEqual(payment.event_ids.mapped("to_state"), ["pending", "approved"])

    def test_decline_then_another_attempt(self):
        order = str(uuid.uuid4())
        self.scenario("decline")
        first = self.pay(order=order)
        self.assertEqual(first["state"], "declined")
        self.scenario("approve")
        second = self.pay(order=order)
        self.assertEqual(second["state"], "approved", "a declined attempt does not block a new one")

    def test_lost_answer_blocks_new_charge(self):
        order = str(uuid.uuid4())
        self.scenario("timeout_approve")
        first = self.pay(order=order)
        self.assertEqual(first["state"], "unknown")
        again = self.pay(order=order)
        self.assertTrue(again.get("blocked"), "no second charge while the first is unknown")
        self.assertEqual(again["op_id"], first["op_id"])
        self.assertEqual(self.env["billo.terminal.payment"].search_count([("order_uuid", "=", order)]), 1)
        checked = self.api().check_status(first["op_id"])
        self.assertEqual(checked["state"], "approved")
        third = self.pay(order=order)
        self.assertTrue(third.get("repeated"), "an approved sale is never charged again")
        self.assertEqual(third["op_id"], first["op_id"])

    def test_lost_answer_declined_by_status(self):
        self.scenario("timeout_decline")
        info = self.pay()
        self.assertEqual(self.api().check_status(info["op_id"])["state"], "declined")

    def test_same_operation_is_idempotent(self):
        self.scenario("approve")
        order, op = str(uuid.uuid4()), str(uuid.uuid4())
        first = self.pay(order=order, op=op)
        second = self.pay(order=order, op=op)
        self.assertTrue(second.get("repeated"))
        self.assertEqual(self.env["billo.terminal.payment"].search_count([("op_id", "=", op)]), 1)
        self.assertEqual(first["provider_tx_id"], second["provider_tx_id"])

    def _signed(self, data, secret="s3cret-key"):
        raw = json.dumps(data).encode()
        return raw, hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()

    def test_duplicate_and_conflicting_callback(self):
        self.scenario("timeout_approve")
        info = self.pay()
        Payment = self.env["billo.terminal.payment"]
        raw, sig = self._signed({"op_id": info["op_id"], "state": "approved", "provider_tx_id": "BANK-1",
                                 "card_number": "8600123412345678"})
        self.assertEqual(Payment._callback(self.terminal.id, raw, sig), "approved")
        self.assertEqual(Payment._callback(self.terminal.id, raw, sig), "approved", "a repeated callback changes nothing")
        raw2, sig2 = self._signed({"op_id": info["op_id"], "state": "declined"})
        self.assertEqual(Payment._callback(self.terminal.id, raw2, sig2), "approved", "a final state never changes")
        payment = self.record(info)
        self.assertTrue(payment.needs_review)
        self.assertEqual(payment.provider_tx_id, "BANK-1")
        with self.assertRaises(AccessError):
            Payment._callback(self.terminal.id, raw, "bad")
        with self.assertRaises(AccessError):
            Payment._callback(self.terminal.id, *self._signed({"op_id": info["op_id"]}, "other"))

    def test_refund(self):
        self.scenario("approve")
        order = str(uuid.uuid4())
        self.pay(100000, order=order)
        refund = self.api().refund(self.desk.id, str(uuid.uuid4()), order, 40000, str(uuid.uuid4()))
        self.assertEqual(refund["state"], "approved")
        self.assertEqual(refund["kind"], "refund")
        with self.assertRaises(ValidationError):
            self.api().refund(self.desk.id, str(uuid.uuid4()), order, 70000, str(uuid.uuid4()))
        self.api().refund(self.desk.id, str(uuid.uuid4()), order, 60000, str(uuid.uuid4()))
        with self.assertRaises(UserError):
            self.api().refund(self.desk.id, str(uuid.uuid4()), str(uuid.uuid4()), 1000, str(uuid.uuid4()))

    def test_manual_resolution(self):
        self.scenario("timeout_approve")
        info = self.pay()
        with self.assertRaises(AccessError):
            self.api().resolve_manually(info["op_id"], "approved", "bank slip")
        with self.assertRaises(ValidationError):
            self.api(self.manager).resolve_manually(info["op_id"], "approved", " ")
        done = self.api(self.manager).resolve_manually(info["op_id"], "approved", "bank slip #12 checked")
        self.assertEqual(done["state"], "approved")
        self.assertEqual(self.record(info).event_ids[-1].source, "manual")

    # ---------------------------------------------------------------- safety
    def test_no_sensitive_data(self):
        clean = sanitize({"pan": "8600123412345678", "cvv": "123", "pin": "1234", "message": "card 8600123412345678 ok",
                          "nested": {"secret": "x"}})
        self.assertEqual(clean["pan"], "***")
        self.assertEqual(clean["cvv"], "***")
        self.assertEqual(clean["pin"], "***")
        self.assertEqual(clean["nested"]["secret"], "***")
        self.assertNotIn("86001234", clean["message"])
        self.assertTrue(clean["message"].endswith("5678 ok"))
        settings = self.env["billo.terminal.settings"].with_user(self.head).get_settings()
        self.assertNotIn("s3cret-key", json.dumps(settings))
        desk = next(d for d in settings["desks"] if d["id"] == self.desk.id)
        self.assertTrue(desk["terminal"]["has_secret"])
        with self.assertRaises(AccessError):
            self.terminal.with_user(self.head).read(["secret"])

    def test_immutable_and_rights(self):
        self.scenario("approve")
        info = self.pay()
        payment = self.record(info)
        with self.assertRaises(UserError):
            payment.write({"state": "declined"})
        with self.assertRaises(UserError):
            payment.unlink()
        with self.assertRaises(UserError):
            payment.event_ids[0].write({"to_state": "x"})
        with self.assertRaises(AccessError):
            self.env["billo.terminal.settings"].with_user(self.cashier).get_settings()
        with self.assertRaises(ValidationError):
            self.terminal.test_mode = False

    def test_shift_reconcile(self):
        self.scenario("approve")
        self.pay(50000)
        self.pay(30000)
        self.scenario("timeout_decline")
        self.pay(10000)
        session = self.env["pos.session"].create({"config_id": self.desk.id, "user_id": self.cashier.id})
        self.env["billo.terminal.payment"].search([("pos_config_id", "=", self.desk.id)]).with_context(
            billo_terminal_post=True).write({"create_date": session.start_at or session.create_date})
        result = self.api().shift_reconcile(self.desk.id)
        self.assertEqual(result["terminal"], 80000)
        self.assertEqual(result["pos"], 0)
        self.assertEqual(result["difference"], 80000)
        self.assertEqual(result["unknown"], 1)

    def test_integration_card(self):
        cards = self.env["billo.integrations"].with_user(self.head).get_cards()
        card = next(c for c in cards if c["key"] == "terminal")
        self.assertEqual(card["dialog"], "terminal")
        self.assertIn(card["status"], ("warning", "error"))


@tagged("post_install", "-at_install", "billo")
class TestBilloTerminalCallbackRoute(HttpCase):
    def test_route_refuses_unsigned(self):
        response = self.url_open("/billo/terminal/callback/999999", data=b"{}", headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 403)
