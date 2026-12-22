{
    "name": "Billo 1C exchange",
    "summary": "CSV packages for 1C:Accounting per STIR and month, without duplicates",
    "description": """
Billo 1C exchange (B12)
=======================
* Package of one company (STIR) and month: entries, invoices, cash and
  bank as CSV files in one ZIP, with the company, period, external IDs,
  amounts, row counts and status.
* Every row carries a stable external ID, so a repeated import updates
  instead of duplicating; preparing the same data again returns the same
  package, changed data gives a new version and the old one is superseded.
* The accountant marks a package as imported after checking it in 1C.
* CSV first; a REST exchange only after the 1C configuration is agreed.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_accounting"],
    "data": ["security/ir.model.access.csv"],
    "assets": {"web.assets_backend": ["billo_1c/static/src/**/*"]},
    "installable": True,
    "license": "LGPL-3",
}
