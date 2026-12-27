# Run in "odoo shell" on a database that has only the base module, BEFORE the Billo modules:
# the firm gets its country and that country's currency. When the accounting module is
# installed afterwards, Odoo loads the chart of accounts of this country (for UZ: l10n_uz,
# the accounts the accounting pages of Billo propose) instead of the generic one in USD.
import os

code = (os.environ.get("BILLO_COUNTRY") or "UZ").upper()
country = env["res.country"].search([("code", "=", code)], limit=1)
if not country:
    raise SystemExit("unknown country code: %s" % code)
company = env.ref("base.main_company")
company.write({"country_id": country.id, "currency_id": country.currency_id.id})  # activates the currency
env.cr.commit()
