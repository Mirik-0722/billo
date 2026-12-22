{
    "name": "Billo Fiscal",
    "summary": "Fiscal receipts per STIR: queue, provider operation ID, recovery, refunds",
    "description": """
Billo fiscalization (B10)
=========================
* One fiscal setting per company (STIR): provider, fiscal module, secret
  key, cash desks, responsible person, test / production switch. Production
  needs the official approval and a test with the real device.
* A paid sale (or return) gets one fiscal document, keyed by the sale:
  a second request never creates a second document.
* The document is queued in the transaction of the sale and sent after it
  is committed; a lost answer gives “unknown” and the status is asked
  before anything is sent again. The payment is never repeated.
* Product lines carry MXIK, package code, VAT and discount; payments are
  split into cash, card and bonus. Wrong or missing data stops the
  document for the responsible person, the sale is not touched.
* Only the DEMO provider exists until a real one is contracted: it
  answers “TEST” and never makes a fiscal sign or QR that looks real.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_pos", "billo_product", "billo_integrations"],
    "data": [
        "security/ir.model.access.csv",
        "data/fiscal_data.xml",
    ],
    "assets": {
        "web.assets_backend": ["billo_fiscal/static/src/integrations/**/*"],
        "point_of_sale._assets_pos": ["billo_fiscal/static/src/epos/**/*"],
    },
    "installable": True,
    "license": "LGPL-3",
}
