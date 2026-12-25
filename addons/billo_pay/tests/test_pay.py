import json
import uuid

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models.providers import PROVIDERS, PayAdapter, provider

SECRET = "click-secret-9f2b71c4"
CODE = "880012345678901234"  # what the scanner reads from the customer's app


@tagged("post_install", "-at_install", "billo")
class TestBilloPay(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.company = cls.env.company
        groups = {"head": "billo_core.group_billo_network_head", "cashier": "billo_core.group_billo_cashier",
                  "manager": "billo_core.group_billo_branch_manager"}
        cls.head, cls.cashier, cls.manager = (
            new_test_user(cls.env, login=f"billo_pay_{name}", groups=group, company_id=cls.company.id,
                          company_ids=[cls.company.id]) for name, group in groups.items())
        warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.company.id)], limit=1)
        desk = cls.env["billo.pos"].with_user(cls.head).save_cash_desk(
            False, {"name": "Pay desk", "company_id": cls.company.id, "warehouse_id": warehouse.id})
        cls.desk = cls.env["pos.config"].browse(desk["id"])
        cls.settings = cls.env["billo.pay.settings"].with_user(cls.head)
        cls.settings.save_account(cls.company.id, "click", {"values": {
            "merchant_id": "12345", "service_id": "67890", "merchant_user_id": "111", "secret_key": SECRET}})
        cls.settings.save_account(cls.company.id, "payme", {"values": {}})
        cls.click = cls.env["billo.pay.account"].search([("company_id", "=", cls.company.id), ("provider", "=", "click")])
        cls.payme = cls.env["billo.pay.account"].search([("company_id", "=", cls.company.id), ("provider", "=", "payme")])

    def api(self, user=None):
        return self.env["billo.pay.payment"].with_user(user or self.cashier)

    def pay(self, amount=150000, order=None, op=None, provider="click", code=CODE):
        return self.api().pay(self.desk.id, order or str(uuid.uuid4()), amount, op or str(uuid.uuid4()), provider, code)

    def record(self, info):
        return self.env["billo.pay.payment"].search([("op_id", "=", info["op_id"])])

    # ---------------------------------------------------------------- settings
    def test_settings_are_built_from_the_providers(self):
        data = self.settings.get_settings()
        self.assertEqual([p["code"] for p in data["providers"]], ["click", "payme"])
        click = data["providers"][0]
        self.assertEqual([(f["key"], f["secret"]) for f in click["fields"]],
                         [("merchant_id", False), ("service_id", False), ("merchant_user_id", False), ("secret_key", True)])
        self.assertEqual({e["value"]: e["available"] for e in click["environments"]},
                         {"demo": True, "test": False, "live": False})
        branch = next(b for b in data["branches"] if b["id"] == self.company.id)
        account = branch["accounts"]["click"]
        self.assertEqual(account["values"], {"merchant_id": "12345", "service_id": "67890", "merchant_user_id": "111"})
        self.assertEqual(account["secrets"], {"secret_key": True})
        self.assertTrue(account["keys_complete"])
        self.assertFalse(branch["accounts"]["payme"]["keys_complete"], "DEMO works without keys")

    def test_secret_never_leaves_the_server(self):
        self.assertNotIn(SECRET, json.dumps(self.settings.get_settings()))
        self.assertNotIn(SECRET, json.dumps(self.api().pos_providers(self.desk.id)))
        with self.assertRaises(AccessError):
            self.click.with_user(self.head).read(["secrets"])
        # an empty secret keeps the saved one; an ID can be changed alone
        self.settings.save_account(self.company.id, "click", {"values": {"merchant_id": "777", "secret_key": ""}})
        self.assertEqual(self.click._adapter().value("secret_key"), SECRET)
        self.assertEqual(self.click._adapter().value("merchant_id"), "777")
        # "forget" switches the provider off and erases the keys
        self.settings.save_account(self.company.id, "click", {"forget": True})
        self.assertFalse(self.click.active)
        self.assertFalse(self.click.secrets)
        self.assertFalse(self.click.settings)

    def test_only_the_head_and_only_demo(self):
        with self.assertRaises(AccessError):
            self.env["billo.pay.settings"].with_user(self.cashier).get_settings()
        with self.assertRaises(AccessError):
            self.env["billo.pay.settings"].with_user(self.manager).save_account(self.company.id, "click", {})
        with self.assertRaises(ValidationError):
            self.settings.save_account(self.company.id, "click", {"environment": "live"})
        with self.assertRaises(ValidationError):
            self.settings.save_account(self.company.id, "payme", {"environment": "test"})
        with self.assertRaises(ValidationError):
            self.settings.save_account(self.company.id, "nobody", {})
        other = self.env["res.company"].create({"name": "Pay other company"})
        with self.assertRaises(AccessError):
            self.settings.save_account(other.id, "click", {})

    def test_a_new_provider_needs_only_its_class(self):
        @provider
        class UzcardWallet(PayAdapter):
            code = "testwallet"
            label = "Test Wallet"
            journal_code = "TWLT"
            sequence = 30
            environments = ("demo", "test")
            fields = ({"key": "shop", "label": "Shop", "secret": False, "required": True},
                      {"key": "token", "label": "Token", "secret": True, "required": True})

            def _start(self, payment, code):
                return {"state": "approved", "provider_tx_id": f"TW-{self.value('shop')}-{len(code)}"}

        self.addCleanup(PROVIDERS.pop, "testwallet", None)
        self.assertIn("testwallet", [p["code"] for p in self.settings.get_settings()["providers"]])
        with self.assertRaises(ValidationError):  # outside DEMO the keys are required
            self.settings.save_account(self.company.id, "testwallet", {"environment": "test", "values": {"shop": "s1"}})
        self.settings.save_account(self.company.id, "testwallet",
                                   {"environment": "test", "values": {"shop": "s1", "token": "t-0k3n-value"}})
        self.assertIn("testwallet", [p["code"] for p in self.api().pos_providers(self.desk.id)])
        info = self.pay(provider="testwallet")
        self.assertEqual((info["state"], info["provider_tx_id"]), ("approved", f"TW-s1-{len(CODE)}"))
        self.assertFalse(info["demo"])

    # ---------------------------------------------------------------- cash desk
    def test_methods_on_the_cash_desk(self):
        providers = self.api().pos_providers(self.desk.id)
        self.assertEqual([(p["code"], p["demo"]) for p in providers], [("click", True), ("payme", True)])
        methods = self.desk.payment_method_ids
        self.assertEqual(sorted(methods.filtered("billo_pay_provider").mapped("name")), ["Click", "Payme"])
        self.assertEqual(self.click.method_id.journal_id.code, "CLICK")
        pos = self.env["billo.pos"]
        self.assertFalse(pos._is_card_method(self.click.method_id), "not the bank terminal")
        card = methods.filtered(pos._is_card_method)
        self.assertEqual(len(card), 1)
        self.assertEqual(pos._card_method(self.company), card)
        # a cash desk created later gets the providers too, also during an open day
        self.env["pos.session"].create({"config_id": self.desk.id, "user_id": self.cashier.id})
        self.settings.save_account(self.company.id, "click", {"active": False})
        self.assertEqual([p["code"] for p in self.api().pos_providers(self.desk.id)], ["payme"])
        self.settings.save_account(self.company.id, "click", {"active": True})
        self.assertEqual([p["code"] for p in self.api().pos_providers(self.desk.id)], ["click", "payme"])

    def test_approve(self):
        info = self.pay(150000)
        self.assertEqual((info["state"], info["provider"], info["provider_label"], info["demo"]),
                         ("approved", "click", "Click", True))
        payment = self.record(info)
        self.assertEqual(payment.amount_minor, 150000, "Click takes so‘m")
        self.assertEqual(payment.event_ids.mapped("to_state"), ["pending", "approved"])
        self.assertEqual(payment.event_ids.mapped("source"), ["pos", "provider"])
        payme = self.record(self.pay(150000, provider="payme"))
        self.assertEqual(payme.amount_minor, 15000000, "Payme takes tiyin")
        self.assertFalse(self.env["billo.terminal.payment"].search([("op_id", "in", [info["op_id"], payme.op_id])]),
                         "kept apart from the bank terminal")

    def test_code_is_required_and_not_stored(self):
        with self.assertRaises(ValidationError):
            self.pay(code="")
        with self.assertRaises(ValidationError):
            self.pay(code="123")
        with self.assertRaises(UserError):
            self.pay(provider="uzum")
        with self.assertRaises(ValidationError):
            self.pay(amount=0)
        payment = self.record(self.pay())
        stored = json.dumps(payment.read()[0], default=str) + json.dumps(payment.event_ids.read(), default=str)
        self.assertNotIn(CODE, stored)

    def test_decline_then_another_attempt(self):
        order = str(uuid.uuid4())
        self.click.demo_scenario = "decline"
        self.assertEqual(self.pay(order=order)["state"], "declined")
        self.click.demo_scenario = "approve"
        self.assertEqual(self.pay(order=order)["state"], "approved")

    def test_lost_answer_blocks_a_new_charge(self):
        order = str(uuid.uuid4())
        self.click.demo_scenario = "timeout_approve"
        first = self.pay(order=order)
        self.assertEqual(first["state"], "unknown")
        again = self.pay(order=order)
        self.assertTrue(again.get("blocked"))
        self.assertEqual(again["op_id"], first["op_id"])
        other = self.pay(order=order, provider="payme")
        self.assertTrue(other.get("blocked"), "nor through another provider")
        self.assertEqual(self.api().check_status(first["op_id"])["state"], "approved")
        paid = self.pay(order=order)
        self.assertTrue(paid.get("repeated"), "paid already: never charged twice")
        self.assertEqual(paid["op_id"], first["op_id"])
        self.assertEqual(self.env["billo.pay.payment"].search_count([("order_uuid", "=", order)]), 1)

    def test_same_operation_is_idempotent(self):
        op, order = str(uuid.uuid4()), str(uuid.uuid4())
        first = self.pay(order=order, op=op)
        second = self.pay(order=order, op=op)
        self.assertEqual(first["state"], "approved")
        self.assertTrue(second.get("repeated"))
        self.assertEqual(self.env["billo.pay.payment"].search_count([("op_id", "=", op)]), 1)

    def test_manual_resolution(self):
        self.click.demo_scenario = "timeout_decline"
        info = self.pay()
        with self.assertRaises(AccessError):
            self.api().resolve_manually(info["op_id"], "approved", "checked in the cabinet")
        done = self.api(self.manager).resolve_manually(info["op_id"], "declined", "not in the Click cabinet")
        self.assertEqual(done["state"], "declined")

    def test_refund(self):
        order = str(uuid.uuid4())
        self.pay(100000, order=order)
        api = self.api()
        with self.assertRaises(UserError):
            api.refund(self.desk.id, str(uuid.uuid4()), str(uuid.uuid4()), 1000, str(uuid.uuid4()))
        with self.assertRaises(ValidationError):
            api.refund(self.desk.id, str(uuid.uuid4()), order, 100001, str(uuid.uuid4()))
        self.assertEqual(api.paid_with(self.desk.id, order), "click")
        part = api.refund(self.desk.id, str(uuid.uuid4()), order, 60000, str(uuid.uuid4()))
        self.assertEqual((part["state"], part["kind"], part["provider"]), ("approved", "refund", "click"))
        with self.assertRaises(ValidationError):
            api.refund(self.desk.id, str(uuid.uuid4()), order, 40001, str(uuid.uuid4()))
        self.assertEqual(api.refund(self.desk.id, str(uuid.uuid4()), order, 40000, str(uuid.uuid4()))["state"], "approved")

    def test_immutable_and_other_branch(self):
        payment = self.record(self.pay())
        with self.assertRaises(UserError):
            payment.write({"state": "declined"})
        with self.assertRaises(UserError):
            payment.unlink()
        with self.assertRaises(UserError):
            payment.event_ids[0].write({"to_state": "x"})
        other = self.env["res.company"].create({"name": "Pay stranger company"})
        stranger = new_test_user(self.env, login="billo_pay_stranger", groups="billo_core.group_billo_cashier",
                                 company_id=other.id, company_ids=[other.id])
        with self.assertRaises(AccessError):
            self.api(stranger).pay(self.desk.id, str(uuid.uuid4()), 1000, str(uuid.uuid4()), "click", CODE)
        with self.assertRaises(UserError):
            self.api(stranger).check_status(payment.op_id)
        with self.assertRaises(AccessError):
            self.env["billo.pay.payment"]._callback(1, b"{}", "x")

    def test_closing_the_day(self):
        self.pay(50000)
        self.pay(30000, provider="payme")
        self.click.demo_scenario = "timeout_decline"
        self.pay(10000)
        session = self.env["pos.session"].create({"config_id": self.desk.id, "user_id": self.cashier.id})
        self.env["billo.pay.payment"].search([("pos_config_id", "=", self.desk.id)]).with_context(
            billo_terminal_post=True).write({"create_date": session.start_at or session.create_date})
        rows = {r["provider"]: r for r in self.api().shift_reconcile(self.desk.id)}
        self.assertEqual((rows["click"]["provider_total"], rows["click"]["pos"], rows["click"]["unknown"]), (50000, 0, 1))
        self.assertEqual((rows["payme"]["provider_total"], rows["payme"]["difference"]), (30000, 30000))
        checks = {c["key"]: c for c in self.env["billo.pos"].with_user(self.cashier).shift_checks(self.desk.id)}
        self.assertFalse(checks["pay_click"]["ok"])
        self.assertEqual(checks["pay_payme"]["label"], "Payme")

    def test_integration_card(self):
        cards = self.env["billo.integrations"].with_user(self.head).get_cards()
        card = next(c for c in cards if c["key"] == "online_pay")
        self.assertEqual(card["dialog"], "online_pay")
        self.assertEqual(card["status"], "warning")
        self.assertIn("Click, Payme", card["status_label"])
