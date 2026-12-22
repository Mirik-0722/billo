import re

from odoo import api, models
from odoo.exceptions import AccessDenied, ValidationError
from odoo.http import request

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PROFILE_FIELDS = ("name", "email", "phone")

ROOT_MENU_XMLID = "billo_web.menu_billo_root"


class BilloWorkspace(models.AbstractModel):
    _inherit = "billo.workspace"

    @api.model
    def _billo_menus(self):
        """Billo sections visible to the current user.

        Visibility is decided by the server (menu groups, installed modules
        and access to the target action), so the sidebar never lists a
        section the user cannot open.
        """
        root = self.env.ref(ROOT_MENU_XMLID, raise_if_not_found=False)
        # _filter_visible_menus() does not check parents: a child menu without
        # groups would be listed for users who cannot see the Billo app.
        if not root or not root._filter_visible_menus():
            return []
        menus = self.env["ir.ui.menu"].search(
            [("id", "child_of", root.id), ("id", "!=", root.id)]
        )._filter_visible_menus()
        result = []
        for menu in menus.sorted(lambda m: (m.sequence, m.id)):
            # Visibility is already decided above with the user's rights;
            # sudo only reads the target page key (action tag / params),
            # which regular users cannot read on ir.actions.client.
            action = menu.sudo().action
            page = False
            if action and action._name == "ir.actions.client" and action.tag == "billo.app":
                page = (action.params or {}).get("page")
            if not page:
                continue
            result.append({
                "id": menu.id,
                "name": menu.name,
                "sequence": menu.sequence,
                "action_id": action.id,
                # URL segment of the section (/odoo/<path>), used by the
                # in-app navigation to keep deep links and reloads working.
                "path": action.path or False,
                "page": page,
            })
        return result

    @api.model
    def get_bootstrap(self):
        res = super().get_bootstrap()
        res["menus"] = self._billo_menus()
        return res

    # ------------------------------------------------------------------
    # My profile (Billo dialog instead of Odoo's preferences form)
    # ------------------------------------------------------------------
    @api.model
    def get_profile(self):
        self._billo_check_user()
        user = self.env.user
        return {
            "name": user.name,
            "login": user.login,
            "email": user.email or "",
            "phone": user.phone or "",
            "company": user.company_id.name,
        }

    @api.model
    def save_profile(self, vals):
        """Update the current user's own name, email and phone."""
        self._billo_check_user()
        vals = dict(vals or {})
        unknown = set(vals) - set(PROFILE_FIELDS)
        if unknown:
            raise ValidationError(self.env._("Unknown fields: %s", ", ".join(sorted(unknown))))
        values = {k: (vals[k] or "").strip() for k in PROFILE_FIELDS if k in vals}
        if "name" in values and not values["name"]:
            raise ValidationError(self.env._("The name is required."))
        if values.get("email") and not EMAIL_RE.match(values["email"]):
            raise ValidationError(self.env._("The email address is not valid."))
        values = {k: v or False for k, v in values.items()}
        # Own user: Odoo allows these fields (SELF_WRITEABLE_FIELDS).
        self.env.user.write(values)
        return self.get_profile()

    @api.model
    def change_my_password(self, old_password, new_password, confirm_password):
        """Change the current user's password and keep the session open."""
        self._billo_check_user()
        new_password = (new_password or "").strip()
        if new_password != (confirm_password or "").strip():
            raise ValidationError(self.env._("The new password and its confirmation do not match."))
        if len(new_password) < 8:
            raise ValidationError(self.env._("The new password must be at least 8 characters long."))
        try:
            self.env["res.users"].change_password(old_password, new_password)
        except AccessDenied:
            raise ValidationError(self.env._("The current password is wrong.")) from None
        if request and request.session.uid == self.env.uid:
            # The session token depends on the password hash: refresh it so the
            # user stays logged in (same as Odoo does when rehashing).
            self.env.flush_all()
            self.env.registry.clear_cache()
            request.session.session_token = self.env.user._compute_session_token(request.session.sid)
        return True
