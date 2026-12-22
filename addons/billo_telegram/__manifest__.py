{
    "name": "Billo Telegram",
    "summary": "Sale notifications of each branch to its Telegram chat through a retrying queue",
    "description": """
Billo Telegram (B11)
====================
* One bot per company (branch): token (kept on the server only), chat,
  language, message types, active switch. Check of the chat and a test
  message for the head of the network.
* A paid sale (or return) puts a message in the queue in the same
  transaction; a scheduled job sends it. The cash desk never waits for
  Telegram.
* The message has branch, cash desk, order, time, amount and payment
  types; never the phone of the customer.
* Retries with growing pauses, a limit, permanent errors stop at once,
  manual resend; a lost answer is marked as a possible duplicate.
* A neutralized (test) database never sends anything.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_pos", "billo_integrations"],
    "data": [
        "security/ir.model.access.csv",
        "data/telegram_data.xml",
    ],
    "assets": {"web.assets_backend": ["billo_telegram/static/src/integrations/**/*"]},
    "installable": True,
    "license": "LGPL-3",
}
