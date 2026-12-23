import hashlib
import hmac
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessDenied, AccessError, ValidationError

CODE_RE = re.compile(r"^[a-z][a-z0-9]{1,30}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Host names that are not customers.
RESERVED_CODES = frozenset({
    "admin", "www", "app", "api", "mail", "billo", "platform", "static", "support", "help", "status",
})
PLANS = [("trial", "Trial"), ("monthly", "Monthly"), ("yearly", "Yearly")]
STATES = [
    ("creating", "Being created"),
    ("active", "Active"),
    ("blocked", "Blocked"),
    ("archived", "Archived"),
    ("failed", "Not created"),
]
JOB_KINDS = [
    ("create", "Create"),
    ("block", "Block"),
    ("unblock", "Unblock"),
    ("archive", "Archive"),
    ("backup", "Back up"),
    ("update", "Update"),
    ("sync", "Synchronise"),
]
JOB_STATES = [("pending", "Waiting"), ("running", "Running"), ("done", "Done"), ("failed", "Failed")]
OPEN_JOBS = ("pending", "running")
# action -> states of the firm it is allowed in
ACTIONS = {
    "block": ("active",),
    "unblock": ("blocked", "archived"),
    "archive": ("active", "blocked"),
    "backup": ("active", "blocked", "archived"),
    "update": ("active", "blocked"),
    "create": ("failed",),  # try again
}
URL_KEY = "billo_platform.url_template"
DEFAULT_URL = "https://%s.billo.uz"
WORKER_ONLINE_SECONDS = 40
EDITABLE = ("name", "admin_email", "contact", "phone", "plan", "price", "paid_until", "note")
MESSAGE_LIMIT = 2000


class BilloPlatformTenant(models.Model):
    _name = "billo.platform.tenant"
    _description = "Billo customer (firm)"
    _order = "name, id"

    name = fields.Char(required=True)
    # The code is the subdomain (<code>.<domain>) and the database (tenant_<code>).
    code = fields.Char(required=True, index=True, copy=False)
    admin_email = fields.Char()
    contact = fields.Char()
    phone = fields.Char()
    plan = fields.Selection(PLANS, default="trial", required=True)
    price = fields.Float("Monthly fee")
    paid_until = fields.Date()
    note = fields.Text()
    state = fields.Selection(STATES, default="creating", required=True)
    block_reason = fields.Char()
    # First password of the firm's administrator, shown to the operator until
    # he hands it over. The administrator must change it at the first sign-in.
    initial_password = fields.Char(copy=False)
    last_backup = fields.Datetime()
    last_backup_dir = fields.Char()
    job_ids = fields.One2many("billo.platform.job", "tenant_id")

    _code_unique = models.Constraint("UNIQUE(code)", "This subdomain is already taken.")


class BilloPlatformJob(models.Model):
    """One action on the server. The panel only queues it; the worker on the
    server (scripts/saas/worker.py) runs scripts/saas/tenant.sh."""

    _name = "billo.platform.job"
    _description = "Billo platform job"
    _order = "id desc"

    tenant_id = fields.Many2one("billo.platform.tenant", ondelete="cascade", index=True)
    kind = fields.Selection(JOB_KINDS, required=True)
    state = fields.Selection(JOB_STATES, default="pending", required=True, index=True)
    reason = fields.Char()
    message = fields.Text()
    user_id = fields.Many2one("res.users")
    started_at = fields.Datetime()
    finished_at = fields.Datetime()

    def _payload(self):
        self.ensure_one()
        tenant = self.tenant_id
        return {
            "id": self.id,
            "kind": self.kind,
            "code": tenant.code or "",
            "email": tenant.admin_email or "",
            "name": tenant.name or "",
            "reason": self.reason or "",
            "url": self.env["billo.platform"]._url(tenant.code) if tenant else "",
        }

    @api.model
    def _worker_claim(self, reset=False):
        """Next job for the worker; ``reset`` when the worker has just started
        (whatever was running then is lost)."""
        if reset:
            for job in self.search([("state", "=", "running")]):
                job._finish(False, self.env._(
                    "The worker restarted while this was running. Check the firm on the server, then repeat."), {})
        job = self.search([("state", "=", "pending")], order="id", limit=1)
        if not job:
            return False
        job.write({"state": "running", "started_at": fields.Datetime.now()})
        self.env["billo.platform"]._announce()
        return job._payload()

    @api.model
    def _worker_done(self, job_id, ok, output, data):
        job = self.browse(int(job_id or 0)).exists()
        if not job or job.state != "running":
            return False
        job._finish(bool(ok), output, data if isinstance(data, dict) else {})
        return True

    def _finish(self, ok, output, data):
        self.ensure_one()
        now = fields.Datetime.now()
        self.write({"state": "done" if ok else "failed", "finished_at": now,
                    "message": (output or "").strip()[-MESSAGE_LIMIT:]})
        tenant = self.tenant_id
        kind = self.kind
        if kind == "sync":
            if ok:
                self._adopt(data.get("tenants") or [])
        elif not tenant:
            pass
        elif kind == "create":
            values = {"state": "active" if ok else "failed"}
            if ok and data.get("password"):
                values["initial_password"] = str(data["password"])[:64]
            tenant.write(values)
        elif ok and kind == "block":
            tenant.write({"state": "blocked", "block_reason": self.reason or False})
        elif ok and kind == "unblock":
            tenant.write({"state": "active", "block_reason": False})
        elif ok and kind in ("archive", "backup"):
            values = {"last_backup": now, "last_backup_dir": str(data.get("backup_dir") or "")[:255] or False}
            if kind == "archive":
                values.update(state="archived", block_reason=False)
            tenant.write(values)
        self.env["billo.platform"]._announce()

    def _adopt(self, found):
        """Firms that exist on the server but not in the panel (created with
        the script) are listed; the state follows the server."""
        Tenant = self.env["billo.platform.tenant"]
        known = {t.code: t for t in Tenant.search([])}
        for item in found:
            code = str((item or {}).get("code") or "")
            state = (item or {}).get("state")
            if not CODE_RE.match(code) or state not in ("active", "blocked", "archived"):
                continue
            tenant = known.get(code)
            if not tenant:
                Tenant.create({"name": code, "code": code, "state": state})
            elif tenant.state in ("active", "blocked", "archived", "failed") and tenant.state != state:
                tenant.state = state


class BilloPlatformWorker(models.Model):
    """The worker of the server: its token (only the hash is kept) and when
    it was last seen."""

    _name = "billo.platform.worker"
    _description = "Billo platform worker"

    token_hash = fields.Char()
    last_seen = fields.Datetime()

    @api.model
    def _get(self):
        return self.search([], limit=1) or self.create({})

    @api.model
    def _set_token(self, token):
        if len(token or "") < 32:
            raise ValidationError(self.env._("The worker token is too short."))
        self._get().token_hash = hashlib.sha256(token.encode()).hexdigest()

    @api.model
    def _check_token(self, token):
        worker = self._get()
        given = hashlib.sha256((token or "").encode()).hexdigest()
        if not worker.token_hash or not hmac.compare_digest(worker.token_hash, given):
            raise AccessDenied()
        now = fields.Datetime.now()
        if not worker.last_seen or now - worker.last_seen > timedelta(seconds=10):
            worker.last_seen = now
        return worker

    @api.model
    def _online(self):
        seen = self._get().last_seen
        return bool(seen and fields.Datetime.now() - seen < timedelta(seconds=WORKER_ONLINE_SECONDS))


class BilloPlatform(models.AbstractModel):
    """Calls of the platform panel (page "Firms")."""

    _name = "billo.platform"
    _description = "Billo platform panel"

    @api.model
    def _check_admin(self):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_platform.group_billo_platform_admin"):
            raise AccessError(self.env._("Only the Billo platform operator can manage firms."))

    @api.model
    def _url(self, code):
        template = self.env["ir.config_parameter"].sudo().get_param(URL_KEY) or DEFAULT_URL
        return template.replace("%s", code or "")

    @api.model
    def _announce(self):
        """Open panels reload (billo_web live updates)."""
        self.env["billo.live"]._billo_live("platform", self.env["res.company"].sudo().search([]))

    @api.model
    def _job_info(self, job):
        return {
            "id": job.id,
            "kind": job.kind,
            "state": job.state,
            "reason": job.reason or "",
            "message": job.message or "",
            "user": job.user_id.name or "",
            "created": fields.Datetime.to_string(job.create_date) if job.create_date else "",
            "finished": fields.Datetime.to_string(job.finished_at) if job.finished_at else "",
        }

    @api.model
    def _last_jobs(self, tenant, limit):
        # searched, not tenant.job_ids: a job queued in this request is not in the cached list yet
        return self.env["billo.platform.job"].sudo().search([("tenant_id", "=", tenant.id)], order="id desc", limit=limit)

    @api.model
    def _tenant_info(self, tenant, today):
        job = self._last_jobs(tenant, 1)
        return {
            "id": tenant.id,
            "name": tenant.name,
            "code": tenant.code,
            "url": self._url(tenant.code),
            "admin_email": tenant.admin_email or "",
            "contact": tenant.contact or "",
            "phone": tenant.phone or "",
            "plan": tenant.plan,
            "price": tenant.price,
            "paid_until": fields.Date.to_string(tenant.paid_until) if tenant.paid_until else "",
            "overdue": bool(tenant.state == "active" and tenant.paid_until and tenant.paid_until < today),
            "note": tenant.note or "",
            "state": tenant.state,
            "block_reason": tenant.block_reason or "",
            "has_password": bool(tenant.initial_password),
            "last_backup": fields.Datetime.to_string(tenant.last_backup) if tenant.last_backup else "",
            "busy": job.state in OPEN_JOBS,
            "job": self._job_info(job) if job else False,
        }

    @api.model
    def get_tenants(self):
        self._check_admin()
        Tenant = self.env["billo.platform.tenant"].sudo()
        today = fields.Date.context_today(self)
        tenants = [self._tenant_info(t, today) for t in Tenant.search([])]
        active = [t for t in tenants if t["state"] == "active"]
        return {
            "tenants": tenants,
            "url_example": self._url("firma"),
            "worker_online": self.env["billo.platform.worker"].sudo()._online(),
            "summary": {
                "total": len(tenants),
                "active": len(active),
                "blocked": sum(1 for t in tenants if t["state"] in ("blocked", "archived")),
                "overdue": sum(1 for t in active if t["overdue"]),
                "monthly": sum(t["price"] for t in active),
            },
            "plans": [{"value": value, "label": label} for value, label in
                      self.env["billo.platform.tenant"]._fields["plan"]._description_selection(self.env)],
        }

    # ------------------------------------------------------------------ save
    @api.model
    def _clean(self, vals):
        unknown = set(vals) - set(EDITABLE) - {"code"}
        if unknown:
            raise ValidationError(self.env._("Unknown fields: %s", ", ".join(sorted(unknown))))
        res = {}
        for key in ("name", "admin_email", "contact", "phone", "note"):
            if key in vals:
                res[key] = (vals[key] or "").strip() or False
        if "name" in res and not res["name"]:
            raise ValidationError(self.env._("Enter the name of the firm."))
        if res.get("name") and len(res["name"]) > 80:
            raise ValidationError(self.env._("The name is too long."))
        if res.get("admin_email") and not EMAIL_RE.match(res["admin_email"]):
            raise ValidationError(self.env._("The email address is not valid."))
        if "plan" in vals:
            if vals["plan"] not in dict(PLANS):
                raise ValidationError(self.env._("Unknown plan."))
            res["plan"] = vals["plan"]
        if "price" in vals:
            try:
                res["price"] = float(vals["price"] or 0)
            except (TypeError, ValueError):
                res["price"] = -1
            if not 0 <= res["price"] <= 1e12:
                raise ValidationError(self.env._("The monthly fee is not valid."))
        if "paid_until" in vals:
            try:
                res["paid_until"] = fields.Date.to_date(vals["paid_until"]) if vals["paid_until"] else False
            except (TypeError, ValueError):
                raise ValidationError(self.env._("The paid-until date is not valid.")) from None
        return res

    @api.model
    def _queue(self, kind, tenant=None, reason=None):
        Job = self.env["billo.platform.job"].sudo()
        domain = [("state", "in", OPEN_JOBS), ("tenant_id", "=", tenant.id if tenant else False)]
        if not tenant:
            domain.append(("kind", "=", kind))
        if Job.search_count(domain, limit=1):
            raise ValidationError(
                self.env._("“%s” is busy with another action. Wait until it is finished.", tenant.name) if tenant
                else self.env._("This is already in the queue."))
        job = Job.create({"tenant_id": tenant.id if tenant else False, "kind": kind,
                          "reason": (reason or "").strip()[:200] or False, "user_id": self.env.uid})
        self._announce()
        return job

    @api.model
    def create_tenant(self, vals):
        """New firm: the subdomain and the database are made on the server
        by the worker (several minutes)."""
        self._check_admin()
        vals = dict(vals or {})
        code = (vals.pop("code", "") or "").strip().lower()
        if not CODE_RE.match(code):
            raise ValidationError(self.env._(
                "The subdomain: 2–31 lowercase Latin letters and digits, starting with a letter."))
        if code in RESERVED_CODES:
            raise ValidationError(self.env._("The subdomain “%s” is reserved.", code))
        values = self._clean(vals)
        if not values.get("name"):
            raise ValidationError(self.env._("Enter the name of the firm."))
        if not values.get("admin_email"):
            raise ValidationError(self.env._("Enter the email of the firm's administrator: he signs in with it."))
        Tenant = self.env["billo.platform.tenant"].sudo()
        if Tenant.search_count([("code", "=", code)], limit=1):
            raise ValidationError(self.env._("The subdomain “%s” is already taken.", code))
        tenant = Tenant.create(dict(values, code=code, state="creating"))
        self._queue("create", tenant)
        return self._tenant_info(tenant, fields.Date.context_today(self))

    @api.model
    def _tenant(self, tenant_id):
        tenant = self.env["billo.platform.tenant"].sudo().browse(int(tenant_id or 0)).exists()
        if not tenant:
            raise ValidationError(self.env._("This firm no longer exists."))
        return tenant

    @api.model
    def save_tenant(self, tenant_id, vals):
        self._check_admin()
        tenant = self._tenant(tenant_id)
        vals = dict(vals or {})
        if "code" in vals and (vals.pop("code") or "").strip().lower() != tenant.code:
            raise ValidationError(self.env._("The subdomain cannot be changed: it is the address of the firm's data."))
        values = self._clean(vals)
        if "admin_email" in values and values["admin_email"] != tenant.admin_email and tenant.state != "failed":
            raise ValidationError(self.env._(
                "The administrator's email is changed inside the firm (Employees), not here."))
        tenant.write(values)
        self._announce()
        return self._tenant_info(tenant, fields.Date.context_today(self))

    @api.model
    def tenant_action(self, tenant_id, action, reason=None):
        """Queue block / unblock / archive / backup / update / create (retry)."""
        self._check_admin()
        tenant = self._tenant(tenant_id)
        if action not in ACTIONS:
            raise ValidationError(self.env._("Unknown action."))
        if tenant.state not in ACTIONS[action]:
            raise ValidationError(self.env._("This cannot be done with “%s” in its current state.", tenant.name))
        if action == "block" and not (reason or "").strip():
            raise ValidationError(self.env._("Write why the firm is blocked: the reason is kept."))
        if action == "create":
            tenant.state = "creating"
        self._queue(action, tenant, reason if action == "block" else None)
        return self._tenant_info(tenant, fields.Date.context_today(self))

    @api.model
    def update_all(self):
        """Queue the module update of every working firm, one by one."""
        self._check_admin()
        Job = self.env["billo.platform.job"].sudo()
        queued = 0
        for tenant in self.env["billo.platform.tenant"].sudo().search([("state", "in", ACTIONS["update"])]):
            if not Job.search_count([("tenant_id", "=", tenant.id), ("state", "in", OPEN_JOBS)], limit=1):
                self._queue("update", tenant)
                queued += 1
        return queued

    @api.model
    def sync(self):
        """Ask the server which firms exist (those made with the script)."""
        self._check_admin()
        self._queue("sync")
        return True

    # ----------------------------------------------------------- credentials
    @api.model
    def get_credentials(self, tenant_id):
        self._check_admin()
        tenant = self._tenant(tenant_id)
        return {"url": self._url(tenant.code), "login": tenant.admin_email or "",
                "password": tenant.initial_password or ""}

    @api.model
    def forget_password(self, tenant_id):
        """The operator has handed the first password over: it is erased."""
        self._check_admin()
        self._tenant(tenant_id).initial_password = False
        self._announce()
        return True

    @api.model
    def get_jobs(self, tenant_id):
        self._check_admin()
        tenant = self._tenant(tenant_id)
        return [self._job_info(job) for job in self._last_jobs(tenant, 30)]
