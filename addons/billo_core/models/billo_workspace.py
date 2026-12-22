from odoo import _, api, models
from odoo.exceptions import AccessError, ValidationError

# Role key -> group xml id. The UI only uses these flags to hide controls;
# every server method re-checks access on its own.
BILLO_ROLES = {
    "network_head": "billo_core.group_billo_network_head",
    "branch_manager": "billo_core.group_billo_branch_manager",
    "cashier": "billo_core.group_billo_cashier",
    "storekeeper": "billo_core.group_billo_storekeeper",
    "accountant": "billo_core.group_billo_accountant",
    "admin": "billo_core.group_billo_admin",
    "cost_viewer": "billo_core.group_billo_cost_viewer",
}


class BilloWorkspace(models.AbstractModel):
    """Entry point of the Billo UI.

    Business modules extend :meth:`get_bootstrap` (warehouses, menus, ...) and
    reuse the ``_billo_*`` helpers to validate identifiers coming from the
    browser. Nothing here uses ``sudo()`` for user data: record rules and ACLs
    of the current user always apply.
    """

    _name = "billo.workspace"
    _description = "Billo workspace"

    # ------------------------------------------------------------------
    # Access helpers
    # ------------------------------------------------------------------
    @api.model
    def _billo_check_user(self):
        if not self.env.user.has_group("billo_core.group_billo_user"):
            raise AccessError(_("You do not have access to Billo."))

    @api.model
    def _billo_roles(self):
        user = self.env.user
        return {key: user.has_group(xmlid) for key, xmlid in BILLO_ROLES.items()}

    @api.model
    def _billo_check_companies(self, company_ids=None):
        """Validate company ids sent by the client.

        Only companies that are *active* in the current session
        (``allowed_company_ids`` context, already validated by Odoo against
        the user's companies) are accepted. An empty value means "all active
        companies".

        :raise AccessError: if any id is outside of the active companies.
        :return: ``res.company`` recordset
        """
        active = self.env.companies
        if not company_ids:
            return active
        if isinstance(company_ids, int):
            company_ids = [company_ids]
        try:
            requested = {int(cid) for cid in company_ids}
        except (TypeError, ValueError):
            raise ValidationError(_("Invalid company identifier.")) from None
        if not requested <= set(active.ids):
            raise AccessError(_("Access to this company is not allowed."))
        return self.env["res.company"].browse(sorted(requested))

    # ------------------------------------------------------------------
    # Bootstrap
    # ------------------------------------------------------------------
    @api.model
    def _billo_company_info(self, companies):
        return [
            {
                "id": company.id,
                "name": company.name,
                "vat": company.vat or "",
                "code": company.billo_code or "",
                "currency_id": company.currency_id.id,
                "currency": company.currency_id.name,
            }
            for company in companies
        ]

    @api.model
    def _billo_languages(self):
        return [
            {"code": code, "name": name}
            for code, name in self.env["res.lang"].get_installed()
        ]

    @api.model
    def get_bootstrap(self):
        """Everything the Billo shell needs on first paint."""
        self._billo_check_user()
        user = self.env.user
        return {
            "user": {
                "id": user.id,
                "name": user.name,
                "login": user.login,
                "lang": user.lang or "en_US",
                "tz": user.tz or "Asia/Tashkent",
            },
            "companies": self._billo_company_info(self.env.companies),
            "allowed_companies": self._billo_company_info(user.company_ids),
            "main_company_id": self.env.company.id,
            "languages": self._billo_languages(),
            "roles": self._billo_roles(),
            "menus": [],
            "warehouses": [],
            # Optional capabilities announced by installed Billo modules,
            # e.g. {"receipts": True} from billo_inventory.
            "features": {},
        }

    @api.model
    def set_user_language(self, lang_code):
        """Switch the interface language of the current user."""
        self._billo_check_user()
        installed = dict(self.env["res.lang"].get_installed())
        if lang_code not in installed:
            raise ValidationError(_("This language is not installed."))
        self.env.user.write({"lang": lang_code})
        return True
