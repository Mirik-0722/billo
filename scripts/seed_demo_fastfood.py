"""Demo menu for trial sales in a fast-food place (burgers, lavash, pizza, drinks...).

Run inside the Odoo container, never by hand in SQL:

    odoo shell -c <conf> -d <database> --no-http < scripts/seed_demo_fastfood.py

It goes through Billo's own methods (``billo.catalog.quick_create`` and
``billo.inventory.create_receipt``). Dishes are made to order, so they are
not tracked in stock; bottled drinks are, and arrive with a normal receipt
document. Safe to repeat: every product and the receipt have a request key.
All demo products have the internal reference ``FOOD-...`` so they can be
found and archived before real work starts. No MXIK codes: those are set
per product from the official classifier.

The branch is taken from BILLO_SEED_COMPANY (default below).
"""
import os

COMPANY = os.environ.get("BILLO_SEED_COMPANY") or "Baby Shop - Buxoro"

# (code, category, name, sale price, cost, stock quantity or None for a dish)
PRODUCTS = [
    ("101", "Burgerlar", "Gamburger", 25000, 14000, None),
    ("102", "Burgerlar", "Chizburger", 28000, 16000, None),
    ("103", "Burgerlar", "Dabl chizburger", 39000, 23000, None),
    ("104", "Burgerlar", "Tovuqli burger", 27000, 15000, None),
    ("105", "Lavash va hot-dog", "Lavash mol go‘shtli", 30000, 18000, None),
    ("106", "Lavash va hot-dog", "Lavash tovuqli", 28000, 16000, None),
    ("107", "Lavash va hot-dog", "Lavash pishloqli", 32000, 19000, None),
    ("108", "Lavash va hot-dog", "Mini lavash", 22000, 13000, None),
    ("109", "Lavash va hot-dog", "Hot-dog klassik", 15000, 8000, None),
    ("110", "Lavash va hot-dog", "Hot-dog dabl", 20000, 11000, None),
    ("111", "Pitsa", "Pitsa Margarita 30 sm", 55000, 30000, None),
    ("112", "Pitsa", "Pitsa Pepperoni 30 sm", 69000, 39000, None),
    ("113", "Pitsa", "Pitsa tovuqli 30 sm", 65000, 36000, None),
    ("114", "Sneklar", "Kartoshka fri", 15000, 7000, None),
    ("115", "Sneklar", "Naggets 6 dona", 22000, 12000, None),
    ("116", "Sneklar", "Tovuq qanotchalari 6 dona", 29000, 17000, None),
    ("117", "Sneklar", "Pishloqli tayoqchalar 5 dona", 24000, 13000, None),
    ("118", "Souslar", "Ketchup", 3000, 1200, None),
    ("119", "Souslar", "Pishloqli sous", 4000, 1800, None),
    ("120", "Souslar", "Sarimsoqli sous", 4000, 1800, None),
    ("121", "Ichimliklar", "Coca-Cola 0,5 l", 9000, 6500, 120),
    ("122", "Ichimliklar", "Fanta 0,5 l", 9000, 6500, 96),
    ("123", "Ichimliklar", "Sprite 0,5 l", 9000, 6500, 96),
    ("124", "Ichimliklar", "Coca-Cola 1 l", 13000, 9500, 60),
    ("125", "Ichimliklar", "Suv gazsiz 0,5 l", 4000, 2200, 120),
    ("126", "Ichimliklar", "Qora choy", 5000, 1500, None),
    ("127", "Ichimliklar", "Limonli choy", 7000, 2500, None),
    ("128", "Ichimliklar", "Kofe amerikano", 12000, 5000, None),
    ("129", "Ichimliklar", "Kofe kapuchino", 18000, 8000, None),
    ("130", "Ichimliklar", "Moxito (alkogolsiz)", 18000, 8500, None),
    ("131", "Shirinliklar", "Muzqaymoq", 10000, 5500, None),
    ("132", "Shirinliklar", "Chizkeyk", 22000, 13000, None),
    ("133", "Shirinliklar", "Donat", 12000, 6000, None),
    ("134", "Kombo", "Kombo: chizburger + fri + Coca-Cola", 45000, 29500, None),
    ("135", "Kombo", "Kombo: lavash + fri + Coca-Cola", 47000, 31500, None),
]


def ean13(code):
    """Barcode of the in-store range (prefix 200), with a valid check digit."""
    body = "200000000" + code
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


company = env["res.company"].search([("name", "=", COMPANY)], limit=1)
assert company, f"company {COMPANY!r} not found"
warehouse = env["stock.warehouse"].search([("company_id", "=", company.id)], order="id", limit=1)
assert warehouse, "the company has no warehouse"
admin = env.ref("base.user_admin")
E = env(user=admin.id, context=dict(env.context, lang="uz_UZ", allowed_company_ids=[company.id]))
Catalog, Inventory = E["billo.catalog"], E["billo.inventory"]

categories = {c["name"]: c["id"] for c in Catalog.get_categories()["categories"] if not c["parent_id"]}
show_cost = Catalog._can_see_cost()
lines, created, dishes = [], 0, 0
for code, category, name, price, cost, qty in PRODUCTS:
    if category not in categories:
        categories[category] = Catalog.save_category(False, category)["id"]
    vals = {"name": name, "default_code": f"FOOD-{code}", "list_price": price, "categ_id": categories[category]}
    if qty is None:
        vals["is_storable"] = False  # made to order: no stock, no barcode
        dishes += 1
    else:
        vals["barcode"] = ean13(code)
    if show_cost:
        vals["standard_price"] = cost
    res = Catalog.quick_create(vals, request_key=f"demo-seed-fastfood-{code}")
    created += 0 if res["duplicate_request"] else 1
    if qty is not None:
        lines.append({"product_id": res["product"]["id"], "qty": qty})

doc = Inventory.create_receipt(warehouse.id, lines, note="Demo: fast food ichimliklari uchun boshlang‘ich kirim",
                               request_key="demo-seed-fastfood-receipt-1")
env.cr.commit()
print("SEED company=%s warehouse=%s new_products=%s dishes=%s stocked=%s receipt=%s repeated=%s" % (
    company.name, warehouse.name, created, dishes, len(lines), doc.get("name"), bool(doc.get("duplicate_request"))))
