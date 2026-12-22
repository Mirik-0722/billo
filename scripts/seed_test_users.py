"""Create Billo role test users in a NEUTRALIZED test database.

Usage (never on production):

    bash scripts/seed-test-users.sh billo_test

Passwords are random and printed once to stdout as KEY=VALUE lines; the
wrapper script stores them in .env.test-users (git-ignored).
"""
import secrets

env = env  # noqa: F821  (provided by `odoo shell`)

if env["ir.config_parameter"].sudo().get_param("database.is_neutralized") != "True" \
        and env["ir.config_parameter"].sudo().get_param("database.is_neutralized") != "true":
    raise SystemExit("Refusing to seed users: database is not neutralized (not a test copy).")

companies = env["res.company"].search([], order="id")
if len(companies) < 3:
    raise SystemExit("Need at least 3 companies in the test database.")
c1, c2, c3 = companies[0], companies[1], companies[2]

USERS = [
    # login, name, group xmlid, companies (first = default)
    ("billo.admin@test.local", "Test Billo Admin", "billo_core.group_billo_admin", companies),
    ("billo.head@test.local", "Test Network Head", "billo_core.group_billo_network_head", companies),
    ("billo.manager@test.local", "Test Branch Manager", "billo_core.group_billo_branch_manager", c1),
    ("billo.store@test.local", "Test Storekeeper", "billo_core.group_billo_storekeeper", c1),
    ("billo.cashier@test.local", "Test Cashier", "billo_core.group_billo_cashier", c3),
    ("billo.accountant@test.local", "Test Accountant", "billo_core.group_billo_accountant", c1 | c2),
]

Users = env["res.users"].with_context(no_reset_password=True, active_test=False)
for login, name, group_xmlid, user_companies in USERS:
    password = secrets.token_urlsafe(18)
    vals = {
        "name": name,
        "login": login,
        "password": password,
        "company_id": user_companies[0].id,
        "company_ids": [(6, 0, user_companies.ids)],
        "group_ids": [(6, 0, [env.ref("base.group_user").id, env.ref(group_xmlid).id])],
        "lang": "uz_UZ",
        "tz": "Asia/Tashkent",
        "active": True,
    }
    user = Users.search([("login", "=", login)], limit=1)
    if user:
        user.write(vals)
    else:
        user = Users.create(vals)
    key = login.split("@")[0].replace(".", "_").upper()
    print(f"{key}_LOGIN={login}")
    print(f"{key}_PASSWORD={password}")

env.cr.commit()
