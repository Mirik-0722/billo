import uuid

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloRequest(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_a = new_test_user(cls.env, login="billo_req_a", groups="billo_core.group_billo_cashier")
        cls.user_b = new_test_user(cls.env, login="billo_req_b", groups="billo_core.group_billo_cashier")

    def test_lookup_unknown_key(self):
        Request = self.env["billo.request"].with_user(self.user_a)
        self.assertIsNone(Request._billo_lookup(str(uuid.uuid4()), "test.op"))
        self.assertIsNone(Request._billo_lookup(False, "test.op"))

    def test_begin_done_lookup(self):
        key = str(uuid.uuid4())
        Request = self.env["billo.request"].with_user(self.user_a)
        reservation = Request._billo_begin(key, "test.op", "res.partner")
        partner = self.env["res.partner"].create({"name": "Idempotent"})
        reservation._billo_done(partner)
        self.assertEqual(Request._billo_lookup(key, "test.op"), partner)

    def test_key_of_another_user_or_operation_is_refused(self):
        key = str(uuid.uuid4())
        reservation = self.env["billo.request"].with_user(self.user_a)._billo_begin(key, "test.op", "res.partner")
        reservation._billo_done(self.env["res.partner"])
        with self.assertRaises(AccessError):
            self.env["billo.request"].with_user(self.user_b)._billo_lookup(key, "test.op")
        with self.assertRaises(AccessError):
            self.env["billo.request"].with_user(self.user_a)._billo_lookup(key, "other.op")

    def test_invalid_key(self):
        with self.assertRaises(ValidationError):
            self.env["billo.request"]._billo_lookup("bad key with spaces", "test.op")

    def test_no_direct_access_for_users(self):
        with self.assertRaises(AccessError):
            self.env["billo.request"].with_user(self.user_a).search([])
