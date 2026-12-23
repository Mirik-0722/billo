from odoo.exceptions import AccessDenied, AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

TOKEN = "t" * 40


@tagged("post_install", "-at_install", "billo")
class TestBilloPlatform(TransactionCase):
    """Platform panel: firms, the job queue and the worker protocol."""

    def setUp(self):
        super().setUp()
        self.operator = new_test_user(self.env, login="billo_platform_op",
                                      groups="billo_platform.group_billo_platform_admin")
        self.panel = self.env["billo.platform"].with_user(self.operator)
        self.Job = self.env["billo.platform.job"].sudo()
        self.env["billo.platform.worker"].sudo()._set_token(TOKEN)
        # The panel database may already hold firms: every check is about this test's own.
        self.env["billo.platform.worker"].sudo()._get().last_seen = False
        self.Job.search([("state", "in", ("pending", "running"))]).write({"state": "failed"})
        self.env["ir.config_parameter"].sudo().set_param("billo_platform.url_template", "https://%s.billo.uz")

    def new_firm(self, code="zzshop", **vals):
        return self.panel.create_tenant(dict({"name": "Baby Shop", "code": code, "admin_email": "head@zzshop.uz"}, **vals))

    def work(self, ok=True, output="", data=None):
        """The worker takes the next job and reports."""
        job = self.Job._worker_claim()
        self.assertTrue(job)
        self.Job._worker_done(job["id"], ok, output, data or {})
        return job

    def firm(self, code="zzshop"):
        return next(t for t in self.panel.get_tenants()["tenants"] if t["code"] == code)

    def test_subdomain_rules(self):
        for code in ("Ab", "a", "1abc", "baby-shop", "admin", "www", "x" * 40, ""):
            with self.assertRaises(ValidationError, msg=code):
                self.new_firm(code)
        with self.assertRaises(ValidationError):
            self.panel.create_tenant({"name": "No email", "code": "noemail"})
        with self.assertRaises(ValidationError):
            self.new_firm("okcode", admin_email="not-an-email")
        self.new_firm(" ZzShop ")  # spaces and capitals are normalised
        with self.assertRaises(ValidationError):
            self.new_firm("zzshop")  # taken
        with self.assertRaises(ValidationError):
            self.panel.save_tenant(self.firm()["id"], {"code": "other"})

    def test_create_flow(self):
        income = self.panel.get_tenants()["summary"]["monthly"]
        made = self.new_firm(plan="monthly", price=500000)
        self.assertEqual((made["state"], made["busy"]), ("creating", True))
        self.assertTrue(made["url"].endswith("zzshop.billo.uz"))
        job = self.Job._worker_claim()
        self.assertEqual((job["kind"], job["code"], job["email"], job["name"]),
                         ("create", "zzshop", "head@zzshop.uz", "Baby Shop"))
        self.assertFalse(self.Job._worker_claim(), "one job at a time")
        self.Job._worker_done(job["id"], True, "tenant zzshop created", {"password": "First-Pass-1"})
        firm = self.firm()
        self.assertEqual((firm["state"], firm["busy"], firm["has_password"]), ("active", False, True))
        access = self.panel.get_credentials(firm["id"])
        self.assertEqual((access["login"], access["password"]), ("head@zzshop.uz", "First-Pass-1"))
        self.panel.forget_password(firm["id"])
        self.assertFalse(self.firm()["has_password"])
        self.assertEqual(self.panel.get_credentials(firm["id"])["password"], "")
        self.assertEqual(self.panel.get_tenants()["summary"]["monthly"], income + 500000)

    def test_failed_creation_can_be_repeated(self):
        firm = self.new_firm()
        self.work(ok=False, output="install failed")
        firm = self.firm()
        self.assertEqual(firm["state"], "failed")
        self.assertEqual(firm["job"]["message"], "install failed")
        with self.assertRaises(ValidationError):
            self.panel.tenant_action(firm["id"], "block", "x")
        self.panel.save_tenant(firm["id"], {"admin_email": "new@zzshop.uz"})
        self.panel.tenant_action(firm["id"], "create")
        self.assertEqual(self.work()["email"], "new@zzshop.uz")
        self.assertEqual(self.firm()["state"], "active")

    def test_block_unblock_archive_backup(self):
        firm = self.new_firm()
        self.work()
        with self.assertRaises(ValidationError):
            self.panel.tenant_action(firm["id"], "block")  # no reason
        with self.assertRaises(ValidationError):
            self.panel.tenant_action(firm["id"], "unblock")  # not blocked
        with self.assertRaises(ValidationError):
            self.panel.tenant_action(firm["id"], "drop")  # there is no delete
        self.panel.tenant_action(firm["id"], "block", "payment is late")
        with self.assertRaises(ValidationError):
            self.panel.tenant_action(firm["id"], "backup")  # busy
        self.assertEqual(self.firm()["state"], "active", "blocked only when the server has done it")
        self.assertEqual(self.work()["reason"], "payment is late")
        firm = self.firm()
        self.assertEqual((firm["state"], firm["block_reason"]), ("blocked", "payment is late"))
        self.panel.tenant_action(firm["id"], "unblock")
        self.work()
        self.assertEqual(self.firm()["state"], "active")
        self.panel.tenant_action(firm["id"], "backup")
        self.work(data={"backup_dir": "backups/tenants/zzshop/20261223-100000"})
        self.assertTrue(self.firm()["last_backup"])
        self.panel.tenant_action(firm["id"], "update")
        self.work(ok=False, output="FAILED: see backups")
        firm = self.firm()
        self.assertEqual((firm["state"], firm["job"]["state"]), ("active", "failed"), "a failed update changes nothing")
        self.panel.tenant_action(firm["id"], "archive")
        self.work(data={"backup_dir": "backups/tenants/zzshop/20261223-110000"})
        self.assertEqual(self.firm()["state"], "archived")
        self.assertEqual([j["kind"] for j in self.panel.get_jobs(firm["id"])],
                         ["archive", "update", "backup", "unblock", "block", "create"])
        self.assertFalse([m for m in ("delete_tenant", "drop_tenant", "remove_tenant") if hasattr(self.panel, m)],
                         "the panel has no way to delete a firm")

    def test_overdue_and_update_all(self):
        before = self.panel.get_tenants()
        others = sum(1 for t in before["tenants"] if t["state"] in ("active", "blocked"))
        first, second = self.new_firm("zzfirst"), self.new_firm("zzsecond")
        self.work()
        self.work()
        self.panel.save_tenant(first["id"], {"paid_until": "2020-01-01", "price": 300000})
        self.panel.save_tenant(second["id"], {"paid_until": "2999-01-01"})
        data = self.panel.get_tenants()
        self.assertEqual(data["summary"]["overdue"], before["summary"]["overdue"] + 1)
        self.assertTrue(next(t for t in data["tenants"] if t["code"] == "zzfirst")["overdue"])
        self.assertEqual(self.firm("zzfirst")["state"], "active", "an overdue payment never blocks by itself")
        self.assertEqual(self.panel.update_all(), others + 2)
        self.assertEqual(self.panel.update_all(), 0, "already queued")
        queued = self.Job.search([("state", "=", "pending"), ("kind", "=", "update")]).mapped("tenant_id.code")
        self.assertTrue({"zzfirst", "zzsecond"} <= set(queued))

    def test_sync_adopts_server_firms(self):
        self.new_firm()
        self.work()
        self.panel.sync()
        with self.assertRaises(ValidationError):
            self.panel.sync()
        self.work(data={"tenants": [{"code": "zzshop", "state": "blocked"}, {"code": "zzfound", "state": "active"},
                                    {"code": "Bad Code", "state": "active"}, {"code": "zzdropped", "state": "dropped"}]})
        firms = {t["code"]: t["state"] for t in self.panel.get_tenants()["tenants"]}
        self.assertEqual((firms["zzshop"], firms["zzfound"]), ("blocked", "active"))
        self.assertFalse({"Bad Code", "zzdropped"} & set(firms))

    def test_worker_restart_and_token(self):
        firm = self.new_firm()
        self.Job._worker_claim()
        self.assertFalse(self.Job._worker_claim(reset=True), "the lost job is closed, nothing else waits")
        self.assertEqual(self.firm()["state"], "failed")
        Worker = self.env["billo.platform.worker"].sudo()
        self.assertFalse(self.panel.get_tenants()["worker_online"])
        Worker._check_token(TOKEN)
        self.assertTrue(self.panel.get_tenants()["worker_online"])
        for bad in ("", "wrong", TOKEN + "x", None):
            with self.assertRaises(AccessDenied):
                Worker._check_token(bad)
        with self.assertRaises(ValidationError):
            Worker._set_token("short")
        self.assertNotIn(TOKEN, Worker._get().token_hash)
        self.assertFalse(self.Job._worker_done(self.firm()["job"]["id"], True, "late answer", {}), "a closed job stays closed")
        self.assertTrue(firm)

    def test_only_the_operator(self):
        head = new_test_user(self.env, login="billo_platform_head", groups="billo_core.group_billo_network_head")
        stranger = new_test_user(self.env, login="billo_platform_stranger", groups="base.group_user")
        for user in (head, stranger):
            api = self.env["billo.platform"].with_user(user)
            for call in (lambda: api.get_tenants(), lambda: api.create_tenant({"name": "X", "code": "xfirm", "admin_email": "a@b.uz"}),
                         lambda: api.sync(), lambda: api.update_all()):
                with self.assertRaises(AccessError):
                    call()
        menus = self.env["billo.workspace"].with_user(head).get_bootstrap()["menus"]
        self.assertNotIn("platform_tenants", [m["page"] for m in menus])
        menus = self.env["billo.workspace"].with_user(self.operator).get_bootstrap()["menus"]
        self.assertIn("platform_tenants", [m["page"] for m in menus])
