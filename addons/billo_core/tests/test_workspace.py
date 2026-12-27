from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloWorkspace(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env["res.company"].create({"name": "Billo Test A"})
        cls.company_b = cls.env["res.company"].create({"name": "Billo Test B"})
        cls.cashier = new_test_user(
            cls.env, login="billo_ws_cashier", groups="billo_core.group_billo_cashier",
            company_id=cls.company_a.id, company_ids=[cls.company_a.id],
        )
        cls.head = new_test_user(
            cls.env, login="billo_ws_head", groups="billo_core.group_billo_network_head",
            company_id=cls.company_a.id, company_ids=[cls.company_a.id, cls.company_b.id],
        )
        cls.outsider = new_test_user(cls.env, login="billo_ws_outsider", groups="base.group_user")

    def _ws(self, user, companies):
        return self.env["billo.workspace"].with_user(user).with_context(allowed_company_ids=companies.ids)

    def test_roles_hierarchy(self):
        roles = self._ws(self.head, self.company_a)._billo_roles()
        self.assertTrue(roles["network_head"])
        self.assertTrue(roles["branch_manager"], "network head implies branch manager")
        self.assertTrue(roles["cost_viewer"])
        self.assertFalse(roles["admin"])
        roles = self._ws(self.cashier, self.company_a)._billo_roles()
        self.assertEqual([k for k, v in roles.items() if v], ["cashier"])

    def test_bootstrap_requires_billo_role(self):
        with self.assertRaises(AccessError):
            self.env["billo.workspace"].with_user(self.outsider).get_bootstrap()

    def test_bootstrap_lists_active_companies_only(self):
        data = self._ws(self.head, self.company_a).get_bootstrap()
        self.assertEqual([c["id"] for c in data["companies"]], [self.company_a.id])
        self.assertEqual({c["id"] for c in data["allowed_companies"]}, {self.company_a.id, self.company_b.id})
        data = self._ws(self.head, self.company_a | self.company_b).get_bootstrap()
        self.assertEqual(len(data["companies"]), 2)

    def test_check_companies_rejects_foreign_ids(self):
        ws = self._ws(self.cashier, self.company_a)
        self.assertEqual(ws._billo_check_companies(None), self.company_a)
        self.assertEqual(ws._billo_check_companies([self.company_a.id]), self.company_a)
        with self.assertRaises(AccessError):
            ws._billo_check_companies([self.company_b.id])
        with self.assertRaises(ValidationError):
            ws._billo_check_companies(["not-a-number"])
        # A company that is allowed for the user but not active in the session.
        ws_head = self._ws(self.head, self.company_a)
        with self.assertRaises(AccessError):
            ws_head._billo_check_companies([self.company_b.id])

    def test_foreign_company_in_context_is_refused(self):
        with self.assertRaises(AccessError):
            self._ws(self.cashier, self.company_b).get_bootstrap()

    def test_set_language(self):
        ws = self._ws(self.cashier, self.company_a)
        with self.assertRaises(ValidationError):
            ws.set_user_language("xx_XX")
        # a firm's database has Uzbek and Russian only: the test installs what it switches to
        self.env["res.lang"]._activate_lang("ru_RU")
        ws.set_user_language("ru_RU")
        self.assertEqual(self.cashier.lang, "ru_RU")
