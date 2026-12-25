{
    "name": "Billo Accounting",
    "summary": "“Accounting” page per STIR: overview, entries, invoices, cash and bank, balance and P&L, tax data",
    "description": """
Billo accounting (B12)
======================
The design screens “Buxgalteriya” over the entries Odoo already posts
(POS sessions, invoices, stock valuation): nothing is posted twice.

* Branch (STIR) and month filter; the head of the network also sees all
  branches together.
* Overview: revenue, cost of goods, operating expenses, profit before
  tax, month-end checks (POS, cash and bank, invoices, taxes).
* Entries with debit / credit turnover and their difference.
* Invoices, cash and bank, P&L and balance sheet (CSV export).
* Tax data are drafts only: the official declaration, the electronic
  invoice (EHF) and the fiscal receipt are separate processes.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_pos", "account", "stock_account"],
    "data": ["security/ir.model.access.csv", "views/billo_accounting_menus.xml"],
    "assets": {"web.assets_backend": ["billo_accounting/static/src/**/*"]},
    "installable": True,
    "license": "LGPL-3",
}
