import hashlib
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

DEVICE_COOKIE = "billo_device"
MAX_PIN_ATTEMPTS = 5
LOCK_MINUTES = 15


def _token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class BilloDevice(models.Model):
    """A computer registered as a cash desk.

    Registration puts a random token in an http-only cookie of that browser;
    only its SHA-256 digest is stored. PIN sign-in works only from a
    registered device, and the device is locked for a while after
    ``MAX_PIN_ATTEMPTS`` wrong PINs.
    """

    _name = "billo.device"
    _description = "Billo cash desk device"
    _order = "company_id, name, id"

    name = fields.Char(required=True)
    company_id = fields.Many2one("res.company", required=True, index=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    token_digest = fields.Char(copy=False, readonly=True, groups="base.group_system")
    registered_by_id = fields.Many2one("res.users", readonly=True, default=lambda self: self.env.user)
    last_login = fields.Datetime(readonly=True)
    failed_attempts = fields.Integer(readonly=True)
    locked_until = fields.Datetime(readonly=True)

    _token_unique = models.UniqueIndex("(token_digest)")

    # ------------------------------------------------------------------
    # Token (server side only, sudo)
    # ------------------------------------------------------------------
    @api.model
    def _billo_from_token(self, token):
        """Active device of ``token`` (sudo recordset, possibly empty)."""
        if not token or not isinstance(token, str) or len(token) > 200:
            return self.sudo().browse()
        return self.sudo().search([("token_digest", "=", _token_digest(token))], limit=1)

    def _billo_lock_remaining(self):
        """Minutes until the device accepts PINs again (0 = not locked)."""
        self.ensure_one()
        if not self.locked_until or self.locked_until <= fields.Datetime.now():
            return 0
        return max(1, int((self.locked_until - fields.Datetime.now()).total_seconds() // 60) + 1)

    def _billo_register_failure(self):
        """Count a wrong PIN; return the attempts left before the lock."""
        self.ensure_one()
        device = self.sudo()
        attempts = device.failed_attempts + 1
        if attempts >= MAX_PIN_ATTEMPTS:
            device.write({
                "failed_attempts": 0,
                "locked_until": fields.Datetime.now() + timedelta(minutes=LOCK_MINUTES),
            })
            return 0
        device.failed_attempts = attempts
        return MAX_PIN_ATTEMPTS - attempts

    def _billo_register_success(self):
        self.ensure_one()
        self.sudo().write({"failed_attempts": 0, "locked_until": False, "last_login": fields.Datetime.now()})

    def _billo_info(self):
        self.ensure_one()
        return {"id": self.id, "name": self.name, "company_id": self.company_id.id, "company": self.company_id.name}

    # ------------------------------------------------------------------
    # Billo API (managers)
    # ------------------------------------------------------------------
    @api.model
    def _billo_check_manager(self):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_branch_manager"):
            raise AccessError(self.env._("Only managers can register cash desk devices."))

    @api.model
    def billo_register(self, name, company_id):
        """Register the current browser; return (device, token).

        Called by the ``/billo/device/register`` route, which stores the token
        in the device cookie.
        """
        self._billo_check_manager()
        name = (name or "").strip()
        if not name:
            raise ValidationError(self.env._("Enter the device name, for example “Cash desk 1”."))
        if len(name) > 64:
            raise ValidationError(self.env._("The device name is too long."))
        company = self.env["billo.workspace"]._billo_check_companies([company_id])
        device = self.create({"name": name, "company_id": company.id})
        token = secrets.token_urlsafe(32)
        device.sudo().token_digest = _token_digest(token)
        return device, token

    def billo_unregister(self):
        """Switch the device off (its cookie no longer opens the PIN page)."""
        self._billo_check_manager()
        self.check_access("write")
        self.write({"active": False})
        return True

    def _billo_after_pin_url(self, user):
        """Where a cashier goes after a PIN sign-in on this device (hook)."""
        self.ensure_one()
        return False
