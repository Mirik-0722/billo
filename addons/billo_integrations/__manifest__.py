{
    "name": "Billo Integrations",
    "summary": "“Integrations” page: one card per external service or device",
    "description": """
Page of the design screen “Integratsiyalar”. Each integration module (bank
terminal B09, fiscal B10, Telegram B11, ...) adds its card on the server
(``billo.integrations._cards``) and its settings dialog in the JS registry
``billo_integration_dialogs``. Cards without a module are shown as
“Not connected”. Secrets are never sent to the browser.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_web"],
    "data": ["views/billo_integrations_menus.xml"],
    "assets": {"web.assets_backend": ["billo_integrations/static/src/**/*"]},
    "installable": True,
    "license": "LGPL-3",
}
