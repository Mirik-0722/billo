from odoo.exceptions import AccessError, ValidationError
from odoo.tests import HttpCase, new_test_user, tagged



@tagged("post_install", "-at_install", "billo")
class TestBilloPin(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env["res.company"].create({"name": "PIN other branch"})
        cls.head = new_test_user(
            cls.env, login="billo_pin_head", password="Billo-pin-head-1",
            groups="billo_core.group_billo_network_head",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.manager = new_test_user(
            cls.env, login="billo_pin_manager", password="Billo-pin-manager-1",
            groups="billo_core.group_billo_branch_manager",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.cashier = new_test_user(
            cls.env, login="billo_pin_cashier", password="Billo-pin-cashier-1",
            groups="billo_core.group_billo_cashier",
            company_id=cls.company.id, company_ids=[cls.company.id],
        )
        cls.stranger = new_test_user(
            cls.env, login="billo_pin_stranger", password="Billo-pin-stranger-1",
            groups="billo_core.group_billo_cashier",
            company_id=cls.other_company.id, company_ids=[cls.other_company.id],
        )
        cls.pin = cls.cashier._billo_generate_pin()
        cls.stranger_pin = cls.stranger._billo_generate_pin()
        cls.manager_pin = cls.manager._billo_generate_pin()
        Device = cls.env["billo.device"].with_user(cls.head).with_context(allowed_company_ids=[cls.company.id])
        cls.device, cls.token = Device.billo_register("Kassa 03", cls.company.id)

    def setUp(self):
        super().setUp()
        self.authenticate(None, None)

    def _post_pin(self, pin, token=None):
        if token is not None:
            self.opener.cookies.set("billo_device", token)
        # CSRF token from the password page (always has a form).
        page = self.url_open("/web/login").text
        csrf = page.split('name="csrf_token" value="')[1].split('"')[0]
        return self.opener.post(f"{self.base_url()}/web/login/pin",
                                data={"pin": pin, "csrf_token": csrf}, allow_redirects=False)

    def test_pin_rules(self):
        self.assertEqual(len(self.pin), 6)
        self.assertTrue(self.pin.isdigit())
        # the only rules: 6 digits and no repeats between employees, so
        # "simple" codes are accepted too
        Users = self.env["res.users"]
        simple = next(p for p in ("111111", "123456", "000000", "654321", "121212") if not Users._billo_user_from_pin(p))
        self.cashier._billo_set_pin(simple)
        self.assertEqual(Users._billo_user_from_pin(simple), self.cashier)
        for wrong in ("12345", "1234567", "12a456", ""):
            with self.assertRaises(ValidationError):
                self.cashier._billo_set_pin(wrong)
        self.cashier._billo_set_pin(self.pin)
        # stored as a keyed digest, never in clear text
        digest = self.cashier.sudo().billo_pin_digest
        self.assertNotIn(self.pin, digest)
        self.assertEqual(self.env["res.users"]._billo_user_from_pin(self.pin), self.cashier)
        # a new PIN replaces the old one
        new = self.cashier._billo_generate_pin()
        self.assertEqual(self.env["res.users"]._billo_user_from_pin(new), self.cashier)
        if new != self.pin:
            self.assertFalse(self.env["res.users"]._billo_user_from_pin(self.pin))

    def test_page_without_device(self):
        res = self.url_open("/web/login/pin")
        self.assertEqual(res.status_code, 200)
        self.assertIn("billo-pin__unregistered", res.text)
        self.assertNotIn("billo-pin__keypad", res.text)
        self.assertIn('href="/web/login/pin"', self.url_open("/web/login").text)

    def test_pin_sign_in(self):
        self.opener.cookies.set("billo_device", self.token)
        page = self.url_open("/web/login/pin").text
        self.assertIn("billo-pin__keypad", page)
        self.assertIn("Kassa 03", page)
        res = self._post_pin(self.pin)
        self.assertIn(res.status_code, (302, 303))
        self.assertTrue(res.headers["Location"].endswith("/odoo/billo"), res.headers["Location"])
        self.assertEqual(self.opener.cookies.get("cids"), str(self.company.id))
        info = self.make_jsonrpc_request("/web/session/get_session_info", {})
        self.assertEqual(info["uid"], self.cashier.id)
        self.assertTrue(self.device.sudo().last_login)

    def test_wrong_pins_lock_the_device(self):
        wrong = "000000" if self.pin != "000000" else "999999"
        for left in (4, 3, 2, 1):
            res = self._post_pin(wrong, self.token)
            self.assertEqual(res.status_code, 200)
            self.assertIn(f": {left}.", res.text)
        res = self._post_pin(wrong, self.token)
        self.assertIn("billo-pin__locked", res.text)
        # even the right PIN is refused while locked
        res = self._post_pin(self.pin, self.token)
        self.assertEqual(res.status_code, 200)
        self.assertIn("billo-pin__locked", res.text)
        self.assertNotIn("cids", self.opener.cookies)

    def test_device_and_company_are_required(self):
        # PIN of an employee of another branch: refused on this device
        res = self._post_pin(self.stranger_pin, self.token)
        self.assertEqual(res.status_code, 200)
        self.assertIn("billo-pin__keypad", res.text)
        # unknown device cookie: no PIN form at all
        res = self._post_pin(self.pin, "forged-token")
        self.assertEqual(res.status_code, 200)
        self.assertNotIn("billo-pin__keypad", res.text)
        # the password form cannot be used to send a PIN credential
        page = self.url_open("/web/login").text
        csrf = page.split('name="csrf_token" value="')[1].split('"')[0]
        res = self.opener.post(f"{self.base_url()}/web/login", allow_redirects=False, data={
            "login": "billo_pin_cashier", "type": "billo_pin", "pin": self.pin,
            "device_token": self.token, "csrf_token": csrf})
        self.assertEqual(res.status_code, 200)
        # an unregistered (archived) device stops working
        self.device.sudo().active = False
        res = self._post_pin(self.pin, self.token)
        self.assertNotIn("billo-pin__keypad", res.text)

    def test_register_route_and_rights(self):
        self.authenticate("billo_pin_head", "Billo-pin-head-1")
        info = self.make_jsonrpc_request("/billo/device/register", {"name": "Kassa 04", "company_id": self.company.id})
        self.assertEqual(info["name"], "Kassa 04")
        self.assertTrue(self.opener.cookies.get("billo_device"))
        boot = self.make_jsonrpc_request("/web/dataset/call_kw/billo.workspace/get_bootstrap", {
            "model": "billo.workspace", "method": "get_bootstrap", "args": [], "kwargs": {}})
        self.assertEqual(boot["pin"]["device"]["name"], "Kassa 04")
        Device = self.env["billo.device"]
        with self.assertRaises(AccessError):
            Device.with_user(self.cashier).billo_register("Kassa 05", self.company.id)
        with self.assertRaises(AccessError):
            Device.with_user(self.manager).with_context(allowed_company_ids=[self.company.id]).billo_register(
                "Kassa 06", self.other_company.id)
        with self.assertRaises(ValidationError):
            Device.with_user(self.manager).billo_register("  ", self.company.id)

    def _post_password(self, login, password):
        page = self.url_open("/web/login").text
        csrf = page.split('name="csrf_token" value="')[1].split('"')[0]
        return self.opener.post(f"{self.base_url()}/web/login", allow_redirects=False,
                                data={"login": login, "password": password, "csrf_token": csrf})

    def test_change_my_pin(self):
        workspace = self.env["billo.workspace"].with_user(self.cashier)
        new_pin = next(p for p in ("583719", "740295", "916384") if p not in (self.pin, self.manager_pin, self.stranger_pin))
        with self.assertRaises(ValidationError):
            workspace.change_my_pin("000000" if self.pin != "000000" else "999999", new_pin, new_pin)  # wrong PIN
        with self.assertRaises(ValidationError):
            workspace.change_my_pin(self.pin, new_pin, "111111")  # mismatch
        with self.assertRaises(ValidationError):
            workspace.change_my_pin(self.pin, self.manager_pin, self.manager_pin)  # PINs never repeat
        self.assertTrue(workspace.change_my_pin(self.pin, new_pin, new_pin))
        self.assertEqual(self.env["res.users"]._billo_user_from_pin(new_pin), self.cashier)
        self.assertFalse(self.env["res.users"]._billo_user_from_pin(self.pin))

    def test_sign_in_rule(self):
        """Only the head (administrator) and the accountant use a password;
        branch managers, storekeepers and cashiers use only their PIN."""
        accountant = new_test_user(self.env, login="billo_pin_accountant", password="Billo-pin-accountant-1",
                                   groups="billo_core.group_billo_accountant",
                                   company_id=self.company.id, company_ids=[self.company.id])
        storekeeper = new_test_user(self.env, login="billo_pin_store", password="Billo-pin-store-1",
                                    groups="billo_core.group_billo_storekeeper",
                                    company_id=self.company.id, company_ids=[self.company.id])
        for user in (self.head, accountant):
            self.assertTrue(user._billo_password_allowed())
            self.assertFalse(user._billo_pin_allowed())
            with self.assertRaises(ValidationError):
                user._billo_generate_pin()
        for user in (self.manager, storekeeper, self.cashier):
            self.assertFalse(user._billo_password_allowed())
            self.assertTrue(user._billo_pin_allowed())
        # password sign-in refused for PIN employees, accepted for the head and the accountant
        for login, password in (("billo_pin_manager", "Billo-pin-manager-1"), ("billo_pin_store", "Billo-pin-store-1"),
                                ("billo_pin_cashier", "Billo-pin-cashier-1")):
            self.assertEqual(self._post_password(login, password).status_code, 200, login)
        for login, password in (("billo_pin_head", "Billo-pin-head-1"), ("billo_pin_accountant", "Billo-pin-accountant-1")):
            self.authenticate(None, None)
            self.assertIn(self._post_password(login, password).status_code, (302, 303), login)
        # the branch manager signs in with his PIN
        self.authenticate(None, None)
        res = self._post_pin(self.manager_pin, self.token)
        self.assertIn(res.status_code, (302, 303))
        self.assertEqual(self.make_jsonrpc_request("/web/session/get_session_info", {})["uid"], self.manager.id)
        # an employee promoted to network head can no longer use the old PIN
        self.authenticate(None, None)
        self.cashier.group_ids |= self.env.ref("billo_core.group_billo_network_head")
        res = self._post_pin(self.pin, self.token)
        self.assertEqual(res.status_code, 200)
