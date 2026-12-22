from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloMenus(TransactionCase):
    def test_menus_follow_groups(self):
        cashier = new_test_user(self.env, login="billo_menu_cashier", groups="billo_core.group_billo_cashier")
        head = new_test_user(self.env, login="billo_menu_head", groups="billo_core.group_billo_network_head")
        cashier_pages = [m["page"] for m in self.env["billo.workspace"].with_user(cashier)._billo_menus()]
        head_pages = [m["page"] for m in self.env["billo.workspace"].with_user(head)._billo_menus()]
        self.assertIn("home", cashier_pages)
        self.assertIn("home", head_pages)
        self.assertLessEqual(set(cashier_pages), set(head_pages))
        for menu in self.env["billo.workspace"].with_user(head)._billo_menus():
            self.assertTrue(menu["action_id"])

    def test_root_menu_not_visible_without_role(self):
        user = new_test_user(self.env, login="billo_menu_plain", groups="base.group_user")
        root = self.env.ref("billo_web.menu_billo_root")
        visible = self.env["ir.ui.menu"].with_user(user).search([("id", "=", root.id)])._filter_visible_menus()
        self.assertFalse(visible)
        self.assertEqual(self.env["billo.workspace"].with_user(user)._billo_menus(), [])


@tagged("post_install", "-at_install", "billo")
class TestBilloProfile(TransactionCase):
    def test_profile_and_password(self):
        user = new_test_user(self.env, login="billo_profile_user", groups="billo_core.group_billo_accountant",
                             password="old-password-1")
        workspace = self.env["billo.workspace"].with_user(user)
        profile = workspace.save_profile({"name": " Aziza  ", "email": "aziza@example.com", "phone": "+998901234567"})
        self.assertEqual(profile["name"], "Aziza")
        self.assertEqual(user.phone, "+998901234567")
        with self.assertRaises(ValidationError):
            workspace.save_profile({"name": ""})
        with self.assertRaises(ValidationError):
            workspace.save_profile({"email": "not-an-email"})
        with self.assertRaises(ValidationError):
            workspace.save_profile({"login": "admin"})
        with self.assertRaises(ValidationError):
            workspace.change_my_password("wrong", "new-password-1", "new-password-1")
        with self.assertRaises(ValidationError):
            workspace.change_my_password("old-password-1", "short", "short")
        with self.assertRaises(ValidationError):
            workspace.change_my_password("old-password-1", "new-password-1", "other-password-1")
        self.assertTrue(workspace.change_my_password("old-password-1", "new-password-1", "new-password-1"))
        self.env.flush_all()
        user.with_user(user)._check_credentials({"login": user.login, "password": "new-password-1", "type": "password"},
                                {"interactive": False})
