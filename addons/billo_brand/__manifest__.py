{
    "name": "Billo Brand",
    "summary": "Billo login page and white-label entry point",
    "description": """
Billo brand
===========
* Login page from the Billo design (docs/design.md, screen 01B): brand panel
  with illustration, sign-in card, Uzbek / Russian switch. No Odoo logo,
  database manager or "Powered by" links.
* After sign-in, Billo users land in the Billo app instead of the Odoo home.
* Billo favicon and page title on the login pages.
* No public sign-up (``auth_signup.invitation_scope = b2b`` at install).
* PIN sign-in on registered cash desk computers (design screen 01A):
  managers register the browser as a cash desk (http-only device cookie,
  only its digest is stored), employees get a random 6-digit PIN (shown
  once, stored as a keyed digest). 5 wrong PINs lock the device for
  15 minutes.
""",
    "version": "19.0.1.1.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["web", "auth_signup", "billo_web"],
    "data": [
        "security/ir.model.access.csv",
        "security/billo_device_security.xml",
        "data/auth_signup_data.xml",
        "views/illustration.xml",
        "views/login_templates.xml",
        "views/pin_templates.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "billo_brand/static/src/scss/login.scss",
            "billo_brand/static/src/js/pin_keypad.js",
        ],
        "web.assets_backend": [
            "billo_brand/static/src/backend/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
