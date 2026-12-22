import hmac
import hashlib
import re
import secrets

from odoo import api, fields, models
from odoo.exceptions import AccessDenied, ValidationError

# The only rules for a PIN: 6 digits, and no two employees with the same PIN.
PIN_RE = re.compile(r"^\d{6}$")


class ResUsers(models.Model):
    _inherit = "res.users"

    billo_pin_digest = fields.Char(copy=False, groups="base.group_system")

    _billo_pin_unique = models.UniqueIndex("(billo_pin_digest)")

    def _billo_password_allowed(self):
        """Email + password sign-in: only the network head (and the
        administrator) and the accountant. Users outside Billo (technical
        Odoo users) keep the standard password sign-in."""
        self.ensure_one()
        user = self.sudo()
        if not user.has_group("billo_core.group_billo_user"):
            return True
        return user.has_group("billo_core.group_billo_network_head") or user.has_group("billo_core.group_billo_accountant")

    def _billo_pin_allowed(self):
        """Every other Billo employee (branch manager, storekeeper, cashier)
        signs in only with a personal 6-digit PIN on a registered device."""
        self.ensure_one()
        user = self.sudo()
        return bool(user.active and user.has_group("billo_core.group_billo_user") and not user._billo_password_allowed())

    def _billo_pin_refused_message(self):
        return self.env._("This employee signs in with email and password, not with a PIN.")

    @api.model
    def _billo_pin_digest(self, pin):
        """Keyed digest of a PIN. PINs are unique in the database, so the
        digest identifies the employee; the key is the database secret."""
        secret = self.env["ir.config_parameter"].sudo().get_param("database.secret") or ""
        return hmac.new(secret.encode(), f"billo-pin:{pin}".encode(), hashlib.sha256).hexdigest()

    @api.model
    def _billo_user_from_pin(self, pin):
        if not isinstance(pin, str) or not PIN_RE.match(pin):
            return self.browse()
        return self.sudo().search([("billo_pin_digest", "=", self._billo_pin_digest(pin))], limit=1)

    def _billo_set_pin(self, pin):
        """Set a PIN chosen by a manager (employee form)."""
        self.ensure_one()
        if not self._billo_pin_allowed():
            raise ValidationError(self._billo_pin_refused_message())
        pin = (pin or "").strip()
        if not PIN_RE.match(pin):
            raise ValidationError(self.env._("The PIN must have exactly 6 digits."))
        digest = self._billo_pin_digest(pin)
        other = self.sudo().with_context(active_test=False).search(
            [("billo_pin_digest", "=", digest), ("id", "!=", self.id)], limit=1)
        if other:
            raise ValidationError(self.env._("This PIN is already used. Choose another one."))
        self.sudo().billo_pin_digest = digest

    def _billo_generate_pin(self):
        """Give the user a new random PIN (no hint that a code belongs to
        somebody else).

        :return: the PIN in clear text, to be shown once.
        """
        self.ensure_one()
        if not self._billo_pin_allowed():
            raise ValidationError(self._billo_pin_refused_message())
        Users = self.sudo().with_context(active_test=False)
        for _attempt in range(100):
            pin = f"{secrets.randbelow(10 ** 6):06d}"
            digest = self._billo_pin_digest(pin)
            if not Users.search_count([("billo_pin_digest", "=", digest)], limit=1):
                self.sudo().billo_pin_digest = digest
                return pin
        raise ValidationError(self.env._("Could not generate a PIN, try again."))

    def _check_credentials(self, credential, env):
        if credential.get("type") != "billo_pin":
            if credential.get("type") == "password" and not self.env.user._billo_password_allowed():
                # PIN-only employee: no sign-in with a password at all.
                raise AccessDenied()
            return super()._check_credentials(credential, env)
        # self.env.user is the user found by login (see res.users._login).
        user = self.env.user
        device = self.env["billo.device"]._billo_from_token(credential.get("device_token"))
        pin = credential.get("pin")
        if (
            not device
            or device._billo_lock_remaining()
            or not isinstance(pin, str)
            or not PIN_RE.match(pin)
            or not user.sudo().billo_pin_digest
            or not hmac.compare_digest(user.sudo().billo_pin_digest, self._billo_pin_digest(pin))
            or device.company_id not in user.sudo().company_ids
            or not user._billo_pin_allowed()
        ):
            raise AccessDenied()
        # Registered device + personal PIN: no second factor on top.
        return {"uid": user.id, "auth_method": "billo_pin", "mfa": "skip"}
