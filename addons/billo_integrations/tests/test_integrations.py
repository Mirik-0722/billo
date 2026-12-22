from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloIntegrations(TransactionCase):
    def test_cards_and_rights(self):
        head = new_test_user(self.env, login="billo_int_head", groups="billo_core.group_billo_network_head")
        cashier = new_test_user(self.env, login="billo_int_cashier", groups="billo_core.group_billo_cashier")
        cards = self.env["billo.integrations"].with_user(head).get_cards()
        keys = [c["key"] for c in cards]
        self.assertEqual(len(keys), len(set(keys)), "one card per integration")
        self.assertTrue({"fiscal", "terminal", "telegram", "online_pay", "printer", "scanner"} <= set(keys))
        with self.assertRaises(AccessError):
            self.env["billo.integrations"].with_user(cashier).get_cards()
