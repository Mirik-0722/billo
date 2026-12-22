{
    "name": "Billo Bank Terminal",
    "summary": "Card payments through the bank terminal: attempts, states, status queries, refunds, reconciliation",
    "description": """
Billo bank terminal (B09)
=========================
* Terminal per cash desk: provider, bank, model, connection (local agent or
  provider cloud), test environment, amount unit (tiyin / so‘m), refund and
  status query support. The secret key stays on the server (system group).
* Every attempt is a record with an immutable operation ID, order, cash
  desk, terminal, amount, state and provider transaction ID; the states are
  created → pending → approved / declined / unknown, with the full history.
* The attempt is committed before the bank is called. A timeout gives
  “unknown”: the cash desk cannot charge again until the provider status is
  known (status query, callback or manual check).
* Callbacks are signed (HMAC-SHA256) and idempotent; a conflicting callback
  is kept for review and never changes a final state.
* Card number, PIN, CVV and secrets are never written to logs or history.
* Shift reconciliation: terminal totals versus POS card payments.
* The real bank protocol is not confirmed yet: the only adapter is “DEMO”,
  allowed in the test environment only.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_pos", "billo_integrations"],
    "data": [
        "security/ir.model.access.csv",
        "data/terminal_data.xml",
    ],
    "assets": {
        "web.assets_backend": ["billo_terminal/static/src/integrations/**/*"],
        "point_of_sale._assets_pos": ["billo_terminal/static/src/epos/**/*"],
    },
    "installable": True,
    "license": "LGPL-3",
}
