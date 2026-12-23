{
    "name": "Billo Web",
    "summary": "Billo interface shell: menu, OWL layout and shared components",
    "description": """
Billo web interface
===================
Adds the *Billo* app (``ir.actions.client`` tag ``billo.app``) with a shared
layout (header, sidebar, footer, active company and warehouse, language and
profile) and reusable components (table, search, pager, state views,
dialogs). Business modules register their pages in the ``billo_pages``
registry and add a menu under ``billo_web.menu_billo_root``; this module
never imports them. Styles are scoped under ``.billo-app`` so other Odoo
screens are not affected.
""",
    "version": "19.0.1.1.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_core", "web", "bus"],
    "data": [
        "views/billo_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_web/static/src/styles/variables.scss",
            "billo_web/static/src/styles/base.scss",
            "billo_web/static/src/core/**/*",
            "billo_web/static/src/components/**/*",
            "billo_web/static/src/layout/**/*",
            "billo_web/static/src/pages/**/*",
        ],
    },
    "application": True,
    "installable": True,
    "license": "LGPL-3",
}
