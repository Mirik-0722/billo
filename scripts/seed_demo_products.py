"""Demo catalogue and stock for trial sales (baby shop: diapers, cereals, formula...).

Run inside the Odoo container, never by hand in SQL:

    odoo shell -c <conf> -d <database> --no-http < scripts/seed_demo_products.py

It goes through Billo's own methods (``billo.catalog.quick_create`` and
``billo.inventory.create_receipt``), so stock arrives with a normal receipt
document. Safe to repeat: every product and the receipt have a request key.
All demo products have the internal reference ``DEMO-...`` so they can be
found and archived before real work starts.
"""
COMPANY = "Baby Shop - Buxoro"

# (code, category, name, sale price, cost, quantity)
PRODUCTS = [
    ("001", "Pampers", "Pampers Premium Care 2 (4–8 kg) 66 dona", 185000, 152000, 30),
    ("002", "Pampers", "Pampers Premium Care 3 (6–10 kg) 74 dona", 245000, 201000, 40),
    ("003", "Pampers", "Pampers Premium Care 4 (9–14 kg) 54 dona", 239000, 196000, 40),
    ("004", "Pampers", "Pampers Pants 5 (12–17 kg) 42 dona", 215000, 176000, 30),
    ("005", "Pampers", "Huggies Elite Soft 3 (5–9 kg) 72 dona", 229000, 188000, 30),
    ("006", "Pampers", "Huggies Ultra Comfort 4 (8–14 kg) 66 dona", 219000, 180000, 30),
    ("007", "Pampers", "Molfix 4 Maxi (7–18 kg) 60 dona", 165000, 135000, 25),
    ("008", "Bolalar ovqatlari", "Nestle sutli bug‘doy kashasi 200 g", 32000, 26000, 60),
    ("009", "Bolalar ovqatlari", "Nestle sutsiz grechka kashasi 200 g", 30000, 24500, 60),
    ("010", "Bolalar ovqatlari", "Heinz sutli suli kashasi 200 g", 34500, 28000, 50),
    ("011", "Bolalar ovqatlari", "Heinz guruchli kasha 200 g", 33000, 27000, 50),
    ("012", "Bolalar ovqatlari", "Gerber nok pyuresi 80 g", 14000, 11000, 80),
    ("013", "Bolalar ovqatlari", "Agusha olma pyuresi 90 g", 9500, 7500, 80),
    ("014", "Bolalar ovqatlari", "FrutoNyanya olma sharbati 200 ml", 8000, 6200, 100),
    ("015", "Bolalar aralashmalari", "Nan Optipro 1 (0–6 oy) 400 g", 115000, 96000, 30),
    ("016", "Bolalar aralashmalari", "Nan Optipro 2 (6–12 oy) 400 g", 118000, 98500, 30),
    ("017", "Bolalar aralashmalari", "Nutrilon Premium 1 400 g", 129000, 108000, 25),
    ("018", "Bolalar aralashmalari", "Similac Gold 1 400 g", 135000, 113000, 25),
    ("019", "Bolalar aralashmalari", "Nestogen 2 (6–12 oy) 600 g", 98000, 81000, 30),
    ("020", "Gigiyena", "Huggies nam salfetka 72 dona", 18500, 14500, 100),
    ("021", "Gigiyena", "Johnson’s bolalar shampuni 300 ml", 42000, 34000, 30),
    ("022", "Gigiyena", "Bubchen bolalar kremi 75 ml", 38000, 31000, 30),
    ("023", "Aksessuarlar", "Avent shishacha 260 ml", 89000, 72000, 20),
    ("024", "Aksessuarlar", "Canpol so‘rg‘ich (0–6 oy)", 25000, 19500, 40),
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
lines, created = [], 0
for code, category, name, price, cost, qty in PRODUCTS:
    if category not in categories:
        categories[category] = Catalog.save_category(False, category)["id"]
    vals = {"name": name, "barcode": ean13(code), "default_code": f"DEMO-{code}",
            "list_price": price, "categ_id": categories[category]}
    if show_cost:
        vals["standard_price"] = cost
    res = Catalog.quick_create(vals, request_key=f"demo-seed-product-{code}")
    created += 0 if res["duplicate_request"] else 1
    lines.append({"product_id": res["product"]["id"], "qty": qty})

doc = Inventory.create_receipt(warehouse.id, lines, note="Demo: sinov savdosi uchun boshlang‘ich kirim",
                               request_key="demo-seed-receipt-1")
env.cr.commit()
print("SEED company=%s warehouse=%s new_products=%s lines=%s receipt=%s repeated=%s" % (
    company.name, warehouse.name, created, len(lines), doc.get("name"), bool(doc.get("duplicate_request"))))
