import logging

from odoo import SUPERUSER_ID, api, http, models
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request

_logger = logging.getLogger(__name__)

STATE_KEY = "billo_saas.state"
PROTECTED_KEYS = {STATE_KEY, "billo_saas.tenant", "billo_saas.reason"}


def tenant_state(env):
    return (env["ir.config_parameter"].sudo().get_param(STATE_KEY) or "active").strip()


class ResUsers(models.Model):
    _inherit = "res.users"

    def _check_credentials(self, credential, env):
        state = tenant_state(self.env)
        if state != "active":
            _logger.info("Sign-in refused: tenant is %s", state)
            raise AccessDenied(self.env._("This Billo account is suspended. Contact Billo support."))
        return super()._check_credentials(credential, env)


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @classmethod
    def _authenticate_explicit(cls, auth):
        super()._authenticate_explicit(auth)
        uid = request.session.uid
        if auth == "user" and uid and uid != SUPERUSER_ID and request.db and tenant_state(request.env) != "active":
            request.session.logout(keep_db=True)
            raise http.SessionExpiredException("tenant suspended")


class IrConfigParameter(models.Model):
    _inherit = "ir.config_parameter"

    def _check_tenant_keys(self, keys):
        if self.env.su or self.env.context.get("install_mode"):
            return
        if PROTECTED_KEYS & set(keys):
            raise UserError(self.env._("The tenant state is changed by the Billo platform only."))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_tenant_keys([v.get("key") for v in vals_list])
        return super().create(vals_list)

    def write(self, vals):
        self._check_tenant_keys(self.mapped("key") + ([vals["key"]] if vals.get("key") else []))
        return super().write(vals)

    def unlink(self):
        self._check_tenant_keys(self.mapped("key"))
        return super().unlink()
