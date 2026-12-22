from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloLogin(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.password = "Billo-login-test-1"
        cls.billo_user = new_test_user(
            cls.env, login="billo_login_user", password=cls.password,
            groups="base.group_user,billo_core.group_billo_accountant",
        )
        cls.plain_user = new_test_user(
            cls.env, login="billo_login_plain", password=cls.password, groups="base.group_user",
        )

    def setUp(self):
        super().setUp()
        # Anonymous session bound to the test database (the server may list several).
        self.authenticate(None, None)

    def test_login_page_is_white_label(self):
        res = self.url_open("/web/login")
        self.assertEqual(res.status_code, 200)
        html = res.text
        self.assertIn("billo-auth", html)
        self.assertIn("billo-auth__illustration", html)
        self.assertIn("<title>Billo</title>", html)
        self.assertIn("/billo_brand/static/img/favicon.png", html)
        for odoo_trace in ("Powered by", "odoo.com", "/web/database/manager", "/web/binary/company_logo",
                           "/web/signup", "passkey_login_link"):
            self.assertNotIn(odoo_trace, html)

    def test_language_switch(self):
        installed = dict(self.env["res.lang"].get_installed())
        if "ru_RU" not in installed:
            self.skipTest("Russian is not installed")
        res = self.url_open("/web/login?lang=ru_RU")
        self.assertIn('lang="ru"', res.text)
        self.assertIn("billo-auth__lang--active", res.text)
        self.assertEqual(self.opener.cookies.get("billo_login_lang"), "ru_RU")
        # An unknown language is ignored, not passed to the context.
        res = self.url_open("/web/login?lang=xx_XX")
        self.assertEqual(res.status_code, 200)

    def _login(self, login):
        page = self.url_open("/web/login").text
        csrf = page.split('name="csrf_token" value="')[1].split('"')[0]
        return self.opener.post(
            f"{self.base_url()}/web/login",
            data={"login": login, "password": self.password, "csrf_token": csrf},
            allow_redirects=False,
        )

    def test_billo_user_lands_in_billo(self):
        res = self._login("billo_login_user")
        self.assertIn(res.status_code, (302, 303))
        self.assertTrue(res.headers["Location"].endswith("/odoo/billo"), res.headers["Location"])

    def test_other_user_keeps_odoo_home(self):
        res = self._login("billo_login_plain")
        self.assertIn(res.status_code, (302, 303))
        self.assertTrue(res.headers["Location"].endswith("/odoo"), res.headers["Location"])
