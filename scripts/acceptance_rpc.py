#!/usr/bin/env python3
"""Billo sprint 1 acceptance checks over JSON-RPC (T02, T03, T04, T05 + cost).

Runs against a TEST server only (default http://127.0.0.1:8071) with the users
created by scripts/seed-test-users.sh. Standard library only.

    python3 scripts/acceptance_rpc.py [--url http://127.0.0.1:8071]

Every check prints PASS/FAIL; the exit code is the number of failures.
"""
import argparse
import http.cookiejar
import json
import pathlib
import sys
import threading
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_users():
    path = ROOT / ".env.test-users"
    if not path.exists():
        sys.exit("Missing .env.test-users: run scripts/seed-test-users.sh <test_db> first.")
    values = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value
    return values


class RpcError(Exception):
    def __init__(self, error):
        data = error.get("data") or {}
        self.name = data.get("name", "")
        self.message = data.get("message") or error.get("message", "")
        super().__init__(f"{self.name}: {self.message}")


class Session:
    def __init__(self, url, db, login, password):
        self.url = url.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        result = self._post("/web/session/authenticate", {"db": db, "login": login, "password": password})
        self.uid = result["uid"]
        self.context = result.get("user_context", {})
        companies = result.get("user_companies") or {}
        self.allowed_company_ids = sorted(int(c) for c in (companies.get("allowed_companies") or {}))
        self.current_company = companies.get("current_company")

    def _post(self, path, params):
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "id": 1, "params": params}).encode()
        request = urllib.request.Request(self.url + path, body, {"Content-Type": "application/json"})
        with self.opener.open(request, timeout=120) as response:
            payload = json.loads(response.read())
        if payload.get("error"):
            raise RpcError(payload["error"])
        return payload["result"]

    def call(self, model, method, *args, company_ids=None, **kwargs):
        context = dict(self.context)
        context["allowed_company_ids"] = company_ids or [self.current_company]
        kwargs["context"] = context
        return self._post(f"/web/dataset/call_kw/{model}/{method}",
                          {"model": model, "method": method, "args": list(args), "kwargs": kwargs})


FAILURES = []


def check(label, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}" + (f" — {detail}" if detail else ""))
    if not condition:
        FAILURES.append(label)


def expect_error(label, func, names=("AccessError",)):
    try:
        func()
    except RpcError as error:
        check(label, any(error.name.endswith(n) for n in names), error.name)
        return
    check(label, False, "no error raised")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8071")
    args = parser.parse_args()
    users = load_users()
    db = users["TEST_DB"]

    def login(prefix):
        return Session(args.url, db, users[f"{prefix}_LOGIN"], users[f"{prefix}_PASSWORD"])

    admin = login("BILLO_ADMIN")
    head = login("BILLO_HEAD")
    manager = login("BILLO_MANAGER")
    cashier = login("BILLO_CASHIER")
    store = login("BILLO_STORE")

    # ---------------------------------------------------------------- T02
    print("\n== T02 login and visible sections per role")
    boot = head.call("billo.workspace", "get_bootstrap", company_ids=head.allowed_company_ids)
    pages = {m["page"] for m in boot["menus"]}
    check("network head sees all allowed companies", len(boot["companies"]) == len(head.allowed_company_ids) >= 4,
          f"{len(boot['companies'])} companies")
    check("network head sees dashboard, products, stock", {"home", "dashboard", "products", "stock"} <= pages,
          ", ".join(sorted(pages)))
    boot_cashier = cashier.call("billo.workspace", "get_bootstrap")
    cashier_pages = {m["page"] for m in boot_cashier["menus"]}
    check("cashier has exactly one company", len(boot_cashier["allowed_companies"]) == 1)
    check("cashier does not see dashboard or stock", not ({"dashboard", "stock"} & cashier_pages),
          ", ".join(sorted(cashier_pages)))
    boot_store = store.call("billo.workspace", "get_bootstrap")
    check("storekeeper sees stock section", "stock" in {m["page"] for m in boot_store["menus"]})

    # ---------------------------------------------------------------- T03
    print("\n== T03 foreign company ids over RPC")
    foreign = next(c for c in admin.allowed_company_ids if c not in cashier.allowed_company_ids)
    expect_error("cashier: bootstrap with a foreign allowed_company_ids is refused",
                 lambda: cashier.call("billo.workspace", "get_bootstrap", company_ids=[foreign]))
    sessions = cashier.call("pos.session", "search_read", [["company_id", "=", foreign]], ["id"])
    check("cashier: pos.session of another company returns nothing", sessions == [], f"{len(sessions)} rows")
    any_wh = admin.call("stock.warehouse", "search_read", [["company_id", "not in", cashier.allowed_company_ids]],
                        ["id"], company_ids=admin.allowed_company_ids)
    if any_wh:
        expect_error("cashier: warehouse of another company is refused",
                     lambda: cashier.call("billo.catalog", "search_products", warehouse_id=any_wh[0]["id"]))
    else:
        check("cashier: warehouse of another company is refused", False, "no foreign warehouse to test")
    expect_error("cashier: dashboard is refused", lambda: cashier.call("billo.dashboard", "get_data"))
    manager_company = manager.allowed_company_ids
    other = next(c for c in admin.allowed_company_ids if c not in manager_company)
    expect_error("branch manager: dashboard for a foreign company is refused",
                 lambda: manager.call("billo.dashboard", "get_data", company_ids=[other]))

    # ---------------------------------------------- cost is not returned
    print("\n== Cost visibility")
    products = cashier.call("billo.catalog", "search_products", limit=5)
    check("cashier: product list has no cost field",
          all("standard_price" not in p for p in products["records"]), f"{len(products['records'])} rows")
    options = cashier.call("billo.catalog", "get_form_options")
    check("cashier: cannot create products", options["can_create"] is False)
    options = manager.call("billo.catalog", "get_form_options")
    check("manager: can create products and see cost", options["can_create"] and options["can_see_cost"])

    # ---------------------------------------------------------------- T04
    print("\n== T04 same barcode submitted in parallel")
    barcode = "00" + uuid.uuid4().hex[:10].upper()  # leading zeros must survive
    results, errors = [], []

    def create(key):
        try:
            s = login("BILLO_MANAGER")
            results.append(s.call("billo.catalog", "quick_create",
                                  {"name": f"T04 taglik {barcode}", "barcode": barcode, "list_price": 125000},
                                  request_key=key))
        except RpcError as error:
            errors.append(error)

    threads = [threading.Thread(target=create, args=(str(uuid.uuid4()),)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    found = admin.call("product.product", "search_read", [["barcode", "=", barcode]], ["id", "barcode"])
    check("6 parallel creates with different keys store one product", len(found) == 1,
          f"{len(found)} products, {len(results)} ok, {len(errors)} refused")
    check("refusals are validation errors", all(e.name.endswith("ValidationError") for e in errors),
          ", ".join(sorted({e.name for e in errors})))
    check("barcode kept as text with leading zeros", found and found[0]["barcode"] == barcode,
          found[0]["barcode"] if found else "")

    same_key = str(uuid.uuid4())
    barcode2 = "0" + uuid.uuid4().hex[:12]
    results.clear()
    errors.clear()
    threads = [threading.Thread(target=lambda: (lambda s: results.append(s.call(
        "billo.catalog", "quick_create", {"name": "T04 double click", "barcode": barcode2}, request_key=same_key)))(
        login("BILLO_MANAGER"))) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    found2 = admin.call("product.product", "search_read", [["barcode", "=", barcode2]], ["id"])
    ids = {r["product"]["id"] for r in results if r.get("product")}
    check("4 parallel submits with the same request key create one product",
          len(found2) == 1 and len(ids) == 1, f"{len(found2)} products, ids returned {sorted(ids)}")
    check("repeats are reported as duplicate_request", sum(r["duplicate_request"] for r in results) == len(results) - 1,
          f"{[r['duplicate_request'] for r in results]}")

    # ---------------------------------------------------------------- T05
    print("\n== T05 receive 100 units and read stock again")
    warehouses = manager.call("billo.workspace", "get_bootstrap")["warehouses"]
    warehouse = warehouses[0]
    product = manager.call("billo.catalog", "quick_create",
                           {"name": f"T05 bo'tqa {uuid.uuid4().hex[:6]}", "barcode": "0" + uuid.uuid4().hex[:11],
                            "list_price": 45000, "is_storable": True},
                           request_key=str(uuid.uuid4()))["product"]
    key = str(uuid.uuid4())
    receipt = manager.call("billo.inventory", "create_receipt", warehouse_id=warehouse["id"],
                           lines=[{"product_id": product["id"], "qty": 100}], note="T05", request_key=key)
    check("receipt validated", receipt.get("state") == "done", f"{receipt.get('name')} {receipt.get('state')}")
    again = manager.call("billo.inventory", "create_receipt", warehouse_id=warehouse["id"],
                         lines=[{"product_id": product["id"], "qty": 100}], note="T05", request_key=key)
    check("repeating the same receipt request returns the same document",
          again.get("id") == receipt.get("id") and again.get("duplicate_request"))
    fresh = login("BILLO_MANAGER")  # new session = page reload
    stock = fresh.call("billo.inventory", "get_stock", warehouse["id"], query=product["barcode"])
    rows = stock["records"]
    check("stock shows 100 units in the receiving warehouse", len(rows) == 1 and rows[0]["on_hand"] == 100,
          f"{rows}")
    others = [w for w in admin.call("billo.workspace", "get_bootstrap", company_ids=admin.allowed_company_ids)
              ["warehouses"] if w["id"] != warehouse["id"]]
    for other_wh in others:
        other_stock = admin.call("billo.inventory", "get_stock", other_wh["id"], query=product["barcode"],
                                 company_ids=admin.allowed_company_ids)
        check(f"no stock appeared in {other_wh['code']}", other_stock["total"] == 0)
    expect_error("opening balance refused once the product has history",
                 lambda: manager.call("billo.inventory", "set_initial_stock", warehouse_id=warehouse["id"],
                                      lines=[{"product_id": product["id"], "qty": 5}],
                                      request_key=str(uuid.uuid4())),
                 names=("ValidationError",))
    expect_error("storekeeper cannot enter opening balances",
                 lambda: store.call("billo.inventory", "set_initial_stock", warehouse_id=warehouse["id"],
                                    lines=[{"product_id": product["id"], "qty": 5}]))

    # ------------------------------------------------------------- dashboard
    print("\n== Dashboard")
    data = head.call("billo.dashboard", "get_data", period="month", company_ids=head.allowed_company_ids)
    check("dashboard answers for the network head", "kpi" in data,
          f"net={data['kpi']['net']} receipts={data['kpi']['receipts']}")
    expect_error("dashboard rejects an inverted custom period",
                 lambda: head.call("billo.dashboard", "get_data", period="custom", date_from="2026-02-01",
                                   date_to="2026-01-01"), names=("ValidationError",))

    print(f"\n{len(FAILURES)} failure(s)")
    for label in FAILURES:
        print(" -", label)
    return len(FAILURES)


if __name__ == "__main__":
    sys.exit(main())
