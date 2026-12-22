from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloStaff(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.branch_a = cls.env["res.company"].create({"name": "Staff A"})
        cls.branch_b = cls.env["res.company"].create({"name": "Staff B"})
        cls.manager = new_test_user(
            cls.env, login="billo_staff_manager", groups="billo_core.group_billo_branch_manager",
            company_id=cls.branch_a.id, company_ids=[cls.branch_a.id],
        )
        cls.head = new_test_user(
            cls.env, login="billo_staff_head", groups="billo_core.group_billo_network_head",
            company_id=cls.branch_a.id, company_ids=[cls.branch_a.id, cls.branch_b.id],
        )
        cls.cashier_b = new_test_user(
            cls.env, login="billo_staff_cashier_b", groups="billo_core.group_billo_cashier",
            company_id=cls.branch_b.id, company_ids=[cls.branch_b.id],
        )

    def staff(self, user):
        return self.env["billo.staff"].with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def cashier_vals(self, **kw):
        vals = {"name": "Madina Ergasheva", "email": "", "phone": "+998900000000", "role": "cashier",
                "company_ids": [self.branch_a.id], "company_id": self.branch_a.id,
                "pin": "582914", "pin_confirm": "582914"}
        vals.update(kw)
        return vals

    def test_manager_adds_cashier_with_pin(self):
        info = self.staff(self.manager).save_employee(False, self.cashier_vals())
        user = self.env["res.users"].browse(info["id"])
        self.assertEqual(info["role"], "cashier")
        self.assertTrue(user.has_group("billo_core.group_billo_cashier"))
        self.assertFalse(user.has_group("billo_core.group_billo_branch_manager"))
        self.assertEqual(user.company_ids, self.branch_a)
        self.assertTrue(user.login.startswith("cashier-"), "no email: technical login, PIN sign-in")
        self.assertEqual(self.env["res.users"]._billo_user_from_pin("582914"), user)
        self.assertTrue(info["has_pin"])
        listed = self.staff(self.manager).get_staff()
        self.assertIn(user.id, [r["id"] for r in listed])
        self.assertNotIn(self.cashier_b.id, [r["id"] for r in listed], "other branches are not visible")

    def test_validation(self):
        staff = self.staff(self.manager)
        with self.assertRaises(ValidationError):
            staff.save_employee(False, self.cashier_vals(name=" "))
        with self.assertRaises(ValidationError):
            staff.save_employee(False, self.cashier_vals(pin_confirm="582915"))
        with self.assertRaises(ValidationError):
            staff.save_employee(False, self.cashier_vals(pin="12345", pin_confirm="12345"))  # not 6 digits
        with self.assertRaises(ValidationError):
            staff.save_employee(False, self.cashier_vals(company_id=False))
        with self.assertRaises(ValidationError):
            staff.save_employee(False, self.cashier_vals(email="not-an-email"))
        with self.assertRaises(ValidationError):
            # storekeepers sign in only with a PIN: it is required
            staff.save_employee(False, self.cashier_vals(role="storekeeper", pin="", pin_confirm=""))
        with self.assertRaises(ValidationError):
            # and never with a password
            staff.save_employee(False, self.cashier_vals(
                role="storekeeper", password="Ombor-parol-1", password_confirm="Ombor-parol-1"))
        staff.save_employee(False, self.cashier_vals())
        with self.assertRaises(ValidationError):
            staff.save_employee(False, self.cashier_vals(name="Other"))  # same PIN

    def test_rights(self):
        staff = self.staff(self.manager)
        # a branch manager cannot create managers, nor give a branch he does not have
        with self.assertRaises(AccessError):
            staff.save_employee(False, self.cashier_vals(role="branch_manager", email="m@example.com", pin=""))
        with self.assertRaises(AccessError):
            staff.save_employee(False, self.cashier_vals(company_ids=[self.branch_a.id, self.branch_b.id]))
        with self.assertRaises(AccessError):
            staff.save_employee(self.head.id, self.cashier_vals())  # higher role
        with self.assertRaises(AccessError):
            staff.save_employee(self.manager.id, self.cashier_vals())  # himself
        with self.assertRaises(AccessError):
            staff.save_employee(self.cashier_b.id, self.cashier_vals())  # other branch
        cashier = new_test_user(self.env, login="billo_staff_cashier", groups="billo_core.group_billo_cashier",
                                company_id=self.branch_a.id, company_ids=[self.branch_a.id])
        with self.assertRaises(AccessError):
            self.staff(cashier).get_staff()

    def test_head_promotes_and_archives(self):
        staff = self.staff(self.head)
        info = staff.save_employee(False, self.cashier_vals(email="dilnoza@example.com"))
        user = self.env["res.users"].browse(info["id"])
        self.assertEqual(user.login, "dilnoza@example.com")
        self.assertEqual(info["status"], "active", "a cashier with a PIN is active")
        # a branch manager also signs in with the PIN: it is kept
        info = staff.save_employee(user.id, self.cashier_vals(
            email="dilnoza@example.com", role="branch_manager", pin="", pin_confirm=""))
        self.assertEqual(info["role"], "branch_manager")
        self.assertTrue(info["has_pin"])
        # an accountant uses email and password: the PIN is removed
        info = staff.save_employee(user.id, self.cashier_vals(
            email="dilnoza@example.com", role="accountant", pin="", pin_confirm="",
            company_ids=[self.branch_a.id, self.branch_b.id]))
        self.assertEqual(info["role"], "accountant")
        self.assertFalse(info["has_pin"])
        self.assertFalse(user.has_group("billo_core.group_billo_network_head"))
        self.assertEqual(user.company_ids, self.branch_a | self.branch_b)
        self.assertTrue(info["all_companies"])
        # archive / restore
        self.assertFalse(staff.set_employee_active(user.id, False)["active"])
        self.assertIn(user.id, [r["id"] for r in staff.get_staff(include_archived=True)])
        self.assertNotIn(user.id, [r["id"] for r in staff.get_staff()])
        self.assertTrue(staff.set_employee_active(user.id, True)["active"])
        # duplicate email
        with self.assertRaises(ValidationError):
            staff.save_employee(False, self.cashier_vals(email="dilnoza@example.com", pin="", pin_confirm=""))

    def test_branch_manager_gets_a_pin_not_an_invitation(self):
        info = self.staff(self.head).save_employee(False, self.cashier_vals(
            name="Filial Menejeri", role="branch_manager", email="menejer@example.com"))
        user = self.env["res.users"].browse(info["id"])
        self.assertTrue(info["has_pin"])
        self.assertFalse(user._billo_password_allowed())
        self.assertEqual(self.env["res.users"]._billo_user_from_pin("582914"), user)
        with self.assertRaises(ValidationError):
            # PINs never repeat
            self.staff(self.head).save_employee(False, self.cashier_vals(name="Boshqa Kassir"))

    def test_initial_password(self):
        staff = self.staff(self.head)
        vals = self.cashier_vals(role="accountant", email="buxgalter@example.com", pin="", pin_confirm="",
                                 password="Boshlang1ch", password_confirm="Boshlang1ch")
        with self.assertRaises(ValidationError):
            staff.save_employee(False, dict(vals, password_confirm="Boshqa123"))
        with self.assertRaises(ValidationError):
            staff.save_employee(False, dict(vals, password="qisqa", password_confirm="qisqa"))
        with self.assertRaises(ValidationError):
            staff.save_employee(False, dict(vals, role="cashier", pin="582914", pin_confirm="582914"))  # PIN roles: no password
        info = staff.save_employee(False, vals)
        user = self.env["res.users"].browse(info["id"])
        self.assertEqual(info["status"], "first_login")
        self.assertTrue(user.billo_must_change_password)
        self.env.flush_all()
        user.with_user(user)._check_credentials(
            {"type": "password", "login": user.login, "password": "Boshlang1ch"}, {"interactive": True})
        # the employee must choose another password, then the flag goes away
        workspace = self.env["billo.workspace"].with_user(user).with_context(allowed_company_ids=user.company_ids.ids)
        self.assertTrue(workspace.get_bootstrap()["must_change_password"])
        with self.assertRaises(ValidationError):
            workspace.change_my_password("Boshlang1ch", "Boshlang1ch", "Boshlang1ch")
        workspace.change_my_password("Boshlang1ch", "MeningParolim9", "MeningParolim9")
        self.assertFalse(user.billo_must_change_password)
        # a forgotten password: the manager gives a new one
        staff.save_employee(user.id, dict(vals, password="YangiParol77", password_confirm="YangiParol77"))
        self.assertTrue(user.billo_must_change_password)
