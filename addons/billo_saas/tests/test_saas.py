from odoo.exceptions import AccessDenied, UserError
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloSaas(HttpCase):
    def setUp(self):
        super().setUp()
        self.user = new_test_user(self.env, login="billo_saas_user", password="billo_saas_user_pw1",
                                  groups="base.group_system")
        self.ICP = self.env["ir.config_parameter"].sudo()

    def test_blocked_tenant_cannot_sign_in(self):
        self.authenticate("billo_saas_user", "billo_saas_user_pw1")
        self.ICP.set_param("billo_saas.state", "blocked")
        with self.assertRaises(AccessDenied):
            self.env["res.users"].with_user(self.user)._check_credentials(
                {"type": "password", "password": "billo_saas_user_pw1"}, {"interactive": True})
        # the open session ends at the next request
        response = self.url_open("/web/session/get_session_info", data="{}", headers={"Content-Type": "application/json"})
        self.assertIn("SessionExpired", response.text)
        self.ICP.set_param("billo_saas.state", "active")
        self.authenticate("billo_saas_user", "billo_saas_user_pw1")

    def test_state_cannot_be_changed_inside_the_tenant(self):
        with self.assertRaises(UserError):
            self.env["ir.config_parameter"].with_user(self.user).set_param("billo_saas.state", "blocked")
        self.ICP.set_param("billo_saas.state", "blocked")  # the platform (superuser) can
        self.assertEqual(self.ICP.get_param("billo_saas.state"), "blocked")
