import re
import secrets

from odoo import Command, api, models
from odoo.exceptions import AccessError, ValidationError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Billo roles, from the highest to the lowest (a user has the highest one).
ROLES = [
    ("admin", "billo_core.group_billo_admin"),
    ("network_head", "billo_core.group_billo_network_head"),
    ("branch_manager", "billo_core.group_billo_branch_manager"),
    ("accountant", "billo_core.group_billo_accountant"),
    ("storekeeper", "billo_core.group_billo_storekeeper"),
    ("cashier", "billo_core.group_billo_cashier"),
]
ROLE_GROUPS = dict(ROLES)
# Who may create / edit whom.
MANAGEABLE = {
    "admin": ["cashier", "storekeeper", "accountant", "branch_manager", "network_head", "admin"],
    "network_head": ["cashier", "storekeeper", "accountant", "branch_manager"],
    "branch_manager": ["cashier", "storekeeper"],
}
# Roles that sign in with email and password (cashiers use a PIN).
MIN_PASSWORD = 8
# Sign-in rule: only the head (and the administrator) and the accountant use
# email + password; every other employee signs in only with a unique PIN.
EMAIL_ROLES = {"admin", "network_head", "accountant"}
PIN_ROLES = {"branch_manager", "storekeeper", "cashier"}


class BilloStaff(models.AbstractModel):
    """Server API of the Billo staff screens (screens 02 and 03).

    Users are created and changed with ``sudo()`` because branch managers do
    not have Odoo's user administration right; every value is checked here
    first: roles the manager may grant, branches he has himself, the user he
    edits must be manageable by him.
    """

    _name = "billo.staff"
    _description = "Billo staff API"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _role_of(self, user):
        user = user.sudo()
        for key, xmlid in ROLES:
            if user.has_group(xmlid):
                return key
        return False

    @api.model
    def _manageable_roles(self):
        self.env["billo.workspace"]._billo_check_user()
        roles = MANAGEABLE.get(self._role_of(self.env.user))
        if not roles:
            raise AccessError(self.env._("You are not allowed to manage employees."))
        return roles

    @api.model
    def _my_companies(self):
        return self.env.user.company_ids

    @api.model
    def _staff_domain(self):
        return [
            ("share", "=", False),
            ("company_ids", "in", self._my_companies().ids),
            ("all_group_ids", "in", self.env.ref("billo_core.group_billo_user").ids),
        ]

    @api.model
    def _check_target(self, user_id, roles):
        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid employee.")) from None
        user = self.env["res.users"].sudo().with_context(active_test=False).search(
            self._staff_domain() + [("id", "=", user_id)])
        if not user or self._role_of(user) not in roles:
            raise AccessError(self.env._("You are not allowed to change this employee."))
        if user == self.env.user:
            raise AccessError(self.env._("Change your own data in “My profile”."))
        return user

    @api.model
    def _status(self, user):
        user = user.sudo()
        if not user.active:
            return "archived"
        if not user.login_date and not user.billo_pin_digest:
            # With an initial password the employee only has to sign in.
            return "first_login" if user.billo_must_change_password else "invited"
        return "active"

    @api.model
    def _employee_info(self, user, roles):
        user = user.sudo()
        mine = self._my_companies()
        companies = user.company_ids & mine
        role = self._role_of(user)
        return {
            "id": user.id,
            "name": user.name,
            "login": user.login,
            "email": user.email or "",
            "phone": user.phone or "",
            "role": role,
            "company_ids": companies.ids,
            "companies": companies.mapped("name"),
            "all_companies": bool(mine) and mine <= user.company_ids,
            "company_id": user.company_id.id if user.company_id in mine else (companies[:1].id or False),
            "pos_config_id": user.billo_pos_config_id.id or False,
            "pos_config": user.billo_pos_config_id.name or "",
            "has_pin": bool(user.billo_pin_digest),
            "status": self._status(user),
            "active": user.active,
            "is_me": user == self.env.user,
            "can_edit": role in roles and user != self.env.user,
        }

    # ------------------------------------------------------------------
    # Read API
    # ------------------------------------------------------------------
    @api.model
    def get_options(self):
        roles = self._manageable_roles()
        companies = self._my_companies()
        configs = self.env["pos.config"].sudo().search([("company_id", "in", companies.ids)], order="name")
        return {
            "roles": roles,
            "companies": [{"id": c.id, "name": c.name} for c in companies.sorted("name")],
            "pos_configs": [{"id": c.id, "name": c.name, "company_id": c.company_id.id} for c in configs],
            "email_roles": sorted(EMAIL_ROLES),
            "pin_roles": sorted(PIN_ROLES),
        }

    @api.model
    def get_staff(self, company_id=False, role=False, include_archived=False):
        roles = self._manageable_roles()
        domain = self._staff_domain()
        if company_id:
            if int(company_id) not in self._my_companies().ids:
                raise AccessError(self.env._("Access to this company is not allowed."))
            domain.append(("company_ids", "in", [int(company_id)]))
        Users = self.env["res.users"].sudo().with_context(active_test=not include_archived)
        users = Users.search(domain, order="name")
        result = [self._employee_info(u, roles) for u in users]
        if role:
            result = [r for r in result if r["role"] == role]
        return result

    @api.model
    def get_employee(self, user_id):
        roles = self._manageable_roles()
        user = self.env["res.users"].sudo().with_context(active_test=False).search(
            self._staff_domain() + [("id", "=", int(user_id))])
        if not user:
            raise AccessError(self.env._("This employee is not available."))
        return self._employee_info(user, roles)

    # ------------------------------------------------------------------
    # Write API
    # ------------------------------------------------------------------
    @api.model
    def _prepare(self, vals, user=None):
        roles = self._manageable_roles()
        name = (vals.get("name") or "").strip()
        if not name:
            raise ValidationError(self.env._("Enter the employee's full name."))
        role = vals.get("role")
        if role not in roles:
            raise AccessError(self.env._("You are not allowed to give this role."))
        email = (vals.get("email") or "").strip().lower()
        if email and not EMAIL_RE.match(email):
            raise ValidationError(self.env._("The email address is not valid."))
        if role in EMAIL_ROLES and not email:
            raise ValidationError(self.env._(
                "Enter the email: this role signs in with email and password."))
        phone = (vals.get("phone") or "").strip()
        try:
            company_ids = {int(c) for c in vals.get("company_ids") or []}
            company_id = int(vals.get("company_id") or 0)
            pos_config_id = int(vals.get("pos_config_id") or 0)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid branch.")) from None
        if not company_ids:
            raise ValidationError(self.env._("Select at least one branch."))
        mine = self._my_companies()
        if not company_ids <= set(mine.ids):
            raise AccessError(self.env._("You cannot give access to a branch you do not have."))
        if company_id not in company_ids:
            raise ValidationError(self.env._("The main branch must be one of the allowed branches."))
        if pos_config_id:
            config = self.env["pos.config"].sudo().browse(pos_config_id).exists()
            if not config or config.company_id.id != company_id:
                raise ValidationError(self.env._("The cash desk must belong to the main branch."))
        login = email or (user.login if user else "")
        if email:
            other = self.env["res.users"].sudo().with_context(active_test=False).search(
                [("login", "=ilike", email), ("id", "!=", user.id if user else 0)], limit=1)
            if other:
                raise ValidationError(self.env._("An account with this email already exists."))
        if not login:
            # Cashier without email: technical login, signs in with the PIN only.
            login = f"cashier-{secrets.token_hex(4)}"
        # Keep the branches the editor cannot see (other branches of the user).
        hidden = (user.company_ids - mine) if user else self.env["res.company"]
        return role, {
            "name": name,
            "login": login,
            "email": email or False,
            "phone": phone or False,
            "company_ids": [Command.set(sorted(company_ids | set(hidden.ids)))],
            "company_id": company_id,
            "billo_pos_config_id": pos_config_id or False,
        }

    @api.model
    def _set_role(self, user, role):
        billo_groups = self.env["res.groups"]
        for _key, xmlid in ROLES:
            billo_groups |= self.env.ref(xmlid)
        commands = [Command.unlink(g.id) for g in billo_groups if g in user.group_ids]
        commands.append(Command.link(self.env.ref(ROLE_GROUPS[role]).id))
        commands.append(Command.link(self.env.ref("base.group_user").id))
        user.write({"group_ids": commands})

    @api.model
    def save_employee(self, user_id, vals):
        """Create (``user_id`` false) or update an employee; return its info."""
        roles = self._manageable_roles()
        vals = dict(vals or {})
        user = self._check_target(user_id, roles) if user_id else None
        role, values = self._prepare(vals, user)
        pin = (vals.get("pin") or "").strip()
        if pin and pin != (vals.get("pin_confirm") or "").strip():
            raise ValidationError(self.env._("The PIN and its confirmation do not match."))
        if pin and role not in PIN_ROLES:
            raise ValidationError(self.env._("This role signs in with email and password, not with a PIN."))
        if role in PIN_ROLES and not pin and not (user and user.billo_pin_digest):
            raise ValidationError(self.env._("Enter the 6-digit PIN: this role signs in only with a PIN."))
        password = vals.get("password") or ""
        if password:
            if role not in EMAIL_ROLES:
                raise ValidationError(self.env._("This role signs in only with a PIN, not with a password."))
            if password != (vals.get("password_confirm") or ""):
                raise ValidationError(self.env._("The password and its confirmation do not match."))
            if len(password.strip()) < MIN_PASSWORD or password != password.strip():
                raise ValidationError(self.env._(
                    "The password must have at least %s characters, without spaces at the start or the end.",
                    MIN_PASSWORD))
        Users = self.env["res.users"].sudo()
        if user:
            user.write(values)
        else:
            # auth_signup sends the invitation email to users with an email,
            # unless the manager gives an initial password.
            # PIN employees get no invitation: they never use a password.
            user = Users.with_context(
                no_reset_password=bool(password) or not values["email"] or role in PIN_ROLES).create(
                dict(values, group_ids=[Command.set([self.env.ref("base.group_user").id])]))
        self._set_role(user, role)
        if role in EMAIL_ROLES and user.billo_pin_digest:
            user.billo_pin_digest = False  # password roles never keep a PIN
        if role in PIN_ROLES and user.billo_must_change_password:
            user.billo_must_change_password = False
        if pin:
            user._billo_set_pin(pin)
        if password:
            # Changing the password also ends the employee's open sessions.
            user.write({"password": password, "billo_must_change_password": True})
        return self._employee_info(user, roles)

    @api.model
    def set_employee_active(self, user_id, active):
        roles = self._manageable_roles()
        user = self._check_target(user_id, roles)
        user.active = bool(active)
        return self._employee_info(user, roles)
