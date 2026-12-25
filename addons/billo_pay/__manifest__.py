{
    "name": "Billo Payment Providers",
    "summary": "Click, Payme and other wallet payments at the cash desk: providers, keys in the settings, attempts, refunds",
    "description": """
Billo payment providers (B09)
=============================
* A universal module: every provider (Click, Payme, later others) is one
  adapter class that declares its name, its settings fields (which of them
  are secret) and the environments it supports. The settings page and the
  cash desk are built from this declaration: a new provider needs no new
  screen.
* The head of the network connects a provider per branch (legal entity) in
  “Integrations”: the IDs and keys of the merchant contract. Secret keys
  stay on the server and are never sent back to the browser or written to
  logs.
* At the cash desk the customer shows the payment code of the provider app,
  the cashier scans it, and the sale is completed after the provider
  approves. The attempt logic is the one of the bank terminal (B09):
  immutable operation ID, created → pending → approved / declined / unknown,
  no second charge while the result is unknown, refunds, history.
* Every provider has its own payment method and journal, so the day totals,
  the receipt and the closing check show Click and Payme separately.
* The protocols of the providers are not confirmed yet: both work in DEMO
  only (no real money moves). The keys can already be saved.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_terminal"],
    "data": [
        "security/ir.model.access.csv",
        "data/pay_data.xml",
    ],
    "assets": {
        "web.assets_backend": ["billo_pay/static/src/integrations/**/*"],
        "point_of_sale._assets_pos": ["billo_pay/static/src/epos/**/*"],
    },
    "installable": True,
    "license": "LGPL-3",
}
