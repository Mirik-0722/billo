#!/usr/bin/env python3
"""T17: 25 cash desks sell in parallel while the head watches the dashboard.

Run against a COPY of the test database (never production): see docs/testing.md.
Credentials are read from .env.test-users (never printed).

Checks: every order is stored once (re-sent and parallel duplicates included),
no order is lost, stock moves match, the dashboard answers during the load, and a
branch user does not see the orders of another legal entity.
Measures p50 / p95 / p99 of order sync and dashboard calls and the error ratio.
"""
import argparse
import http.cookiejar
import json
import pathlib
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[1]
failures = []


def check(label, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}{(' — ' + str(detail)) if detail and not ok else ''}", flush=True)
    if not ok:
        failures.append(label)


def env_users():
    values = {}
    for line in (ROOT / ".env.test-users").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


class RpcError(Exception):
    pass


class Client:
    def __init__(self, url, db):
        self.url, self.db = url, db
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def pin_login(self, device_token, pin):
        """PIN sign-in of a registered cash desk device (branch staff have no password sign-in)."""
        host = urllib.parse.urlparse(self.url).hostname
        self.jar.set_cookie(http.cookiejar.Cookie(
            0, "billo_device", device_token, None, False, host, False, False, "/", True, False, None, False,
            None, None, {}))
        with self.opener.open(self.url + "/web/login/pin", timeout=60) as resp:
            page = resp.read().decode()
        token = re.search(r'name="csrf_token" value="([^"]+)"', page)
        form = urllib.parse.urlencode({"csrf_token": token.group(1) if token else "", "pin": pin}).encode()
        with self.opener.open(urllib.request.Request(self.url + "/web/login/pin", data=form), timeout=60):
            pass
        info = self.rpc("/web/session/get_session_info", {})
        if not info.get("uid"):
            raise RpcError("PIN sign-in failed")
        return info

    def rpc(self, path, params):
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}).encode()
        req = urllib.request.Request(self.url + path, data=body, headers={"Content-Type": "application/json"})
        with self.opener.open(req, timeout=120) as resp:
            data = json.loads(resp.read())
        if data.get("error"):
            error = data["error"]
            raise RpcError((error.get("data") or {}).get("name", "") + ": " + str((error.get("data") or {}).get("message") or error.get("message")))
        return data["result"]

    def login(self, login, password):
        result = self.rpc("/web/session/authenticate", {"db": self.db, "login": login, "password": password})
        if not result.get("uid"):
            raise RpcError("sign-in failed")
        return result

    def call(self, model, method, args=None, kwargs=None, context=None):
        kwargs = dict(kwargs or {})
        if context:
            kwargs["context"] = context
        return self.rpc(f"/web/dataset/call_kw/{model}/{method}",
                        {"model": model, "method": method, "args": args or [], "kwargs": kwargs})


def pct(values, p):
    if not values:
        return 0.0
    values = sorted(values)
    k = max(0, min(len(values) - 1, int(round(p / 100 * len(values) + 0.5)) - 1))
    return values[k]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8073")
    parser.add_argument("--db", default="billo_load")
    parser.add_argument("--desks", type=int, default=25)
    parser.add_argument("--orders", type=int, default=20, help="orders per desk")
    args = parser.parse_args()
    users = env_users()

    head = Client(args.url, args.db)
    info = head.login(users["BILLO_HEAD_LOGIN"], users["BILLO_HEAD_PASSWORD"])
    company_id = info["user_companies"]["current_company"]
    ctx = {"allowed_company_ids": [company_id]}
    warehouse = head.call("stock.warehouse", "search_read", [[["company_id", "=", company_id]]],
                          {"fields": ["id", "name"], "limit": 1}, ctx)[0]

    # ---------------------------------------------------------------- setup
    run = uuid.uuid4().hex[:6]
    print(f"setup: {args.desks} desks in {warehouse['name']} (run {run})", flush=True)
    product = head.call("billo.catalog", "quick_create", [
        {"name": f"T17 taglik {run}", "list_price": 1000, "is_storable": True, "barcode": f"T17{run}"}],
        {"request_key": str(uuid.uuid4())}, ctx)
    product_id = product["product"]["id"]
    head.call("product.product", "write", [[product_id], {"available_in_pos": True, "taxes_id": [[5, 0, 0]]}], {}, ctx)
    start_qty = 100000
    head.call("billo.inventory", "create_receipt", [warehouse["id"], [{"product_id": product_id, "qty": start_qty}]],
              {"request_key": str(uuid.uuid4())}, ctx)
    desks = []
    for i in range(args.desks):
        desk = head.call("billo.pos", "save_cash_desk", [False, {
            "name": f"T17 kassa {i + 1:02d} {run}", "company_id": company_id, "warehouse_id": warehouse["id"]}], {}, ctx)
        config = head.call("pos.config", "read", [[desk["id"]], ["payment_method_ids", "pricelist_id"]], {}, ctx)[0]
        methods = head.call("pos.payment.method", "read", [config["payment_method_ids"], ["is_cash_count"]], {}, ctx)
        cash = next(m["id"] for m in methods if m["is_cash_count"])
        session_id = head.call("pos.session", "create", [{"config_id": desk["id"]}], {}, ctx)
        desks.append({"config": desk["id"], "session": session_id, "cash": cash,
                      "pricelist": (config["pricelist_id"] or [False])[0]})

    def order_payload(desk, order_uuid, qty):
        amount = 1000 * qty
        return {
            "uuid": order_uuid, "session_id": desk["session"], "company_id": company_id,
            "pricelist_id": desk["pricelist"], "state": "paid", "amount_total": amount, "amount_tax": 0,
            "amount_paid": amount, "amount_return": 0,
            "lines": [[0, 0, {"uuid": str(uuid.uuid4()), "product_id": product_id, "qty": qty, "price_unit": 1000,
                              "price_subtotal": amount, "price_subtotal_incl": amount, "discount": 0,
                              "tax_ids": [[6, 0, []]]}]],
            "payment_ids": [[0, 0, {"uuid": str(uuid.uuid4()), "amount": amount, "payment_method_id": desk["cash"]}]],
        }

    # ---------------------------------------------------------------- load
    sync_times, dash_times, errors, conflicts = [], [], [], []
    sent = {}  # uuid -> qty
    lock = threading.Lock()
    stop = threading.Event()

    def desk_worker(index):
        desk = desks[index]
        client = Client(args.url, args.db)
        client.login(users["BILLO_HEAD_LOGIN"], users["BILLO_HEAD_PASSWORD"])  # one browser per desk
        payloads = []
        for n in range(args.orders):
            order_uuid = str(uuid.uuid4())
            qty = 1 + (n % 3)
            payloads.append(order_payload(desk, order_uuid, qty))
            with lock:
                sent[order_uuid] = qty
        for n, payload in enumerate(payloads):
            for attempt in range(2 if n == 4 else 1):  # the 5th order is sent twice (lost answer, retry)
                started = time.perf_counter()
                try:
                    client.call("pos.order", "sync_from_ui", [[json.loads(json.dumps(payload))]], {},
                                {"allowed_company_ids": [company_id]})
                    with lock:
                        sync_times.append(time.perf_counter() - started)
                except (RpcError, urllib.error.URLError, TimeoutError) as error:
                    with lock:
                        errors.append(str(error)[:200])

    def parallel_duplicate():
        """Two tabs send the same order at the same moment: one order is stored."""
        desk = desks[0]
        payload = order_payload(desk, str(uuid.uuid4()), 1)
        with lock:
            sent[payload["uuid"]] = 1
        clients = []
        for _ in range(2):
            client = Client(args.url, args.db)
            client.login(users["BILLO_HEAD_LOGIN"], users["BILLO_HEAD_PASSWORD"])
            clients.append(client)
        barrier = threading.Barrier(2)

        def send(client):
            barrier.wait()
            try:
                client.call("pos.order", "sync_from_ui", [[json.loads(json.dumps(payload))]], {},
                            {"allowed_company_ids": [company_id]})
            except (RpcError, urllib.error.URLError) as error:
                with lock:
                    conflicts.append(str(error)[:200])
        threads = [threading.Thread(target=send, args=(c,)) for c in clients]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # the cash desk retries what failed: the order is found, not created again
        clients[0].call("pos.order", "sync_from_ui", [[json.loads(json.dumps(payload))]], {},
                        {"allowed_company_ids": [company_id]})

    def dashboard_worker():
        client = Client(args.url, args.db)
        client.login(users["BILLO_HEAD_LOGIN"], users["BILLO_HEAD_PASSWORD"])
        while not stop.is_set():
            started = time.perf_counter()
            try:
                client.call("billo.dashboard", "get_data", [], {"period": "today"}, ctx)
                with lock:
                    dash_times.append(time.perf_counter() - started)
            except (RpcError, urllib.error.URLError) as error:
                with lock:
                    errors.append("dashboard: " + str(error)[:200])
            time.sleep(0.5)

    dash_thread = threading.Thread(target=dashboard_worker)
    dash_thread.start()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.desks + 1) as pool:
        futures = [pool.submit(desk_worker, i) for i in range(args.desks)]
        futures.append(pool.submit(parallel_duplicate))
        for future in futures:
            future.result()
    elapsed = time.perf_counter() - started
    stop.set()
    dash_thread.join()

    # ---------------------------------------------------------------- verify
    uuids = list(sent)
    stored = head.call("pos.order", "search_read", [[["uuid", "in", uuids]]],
                       {"fields": ["uuid", "amount_total", "state"]}, ctx)
    by_uuid = {}
    for order in stored:
        by_uuid.setdefault(order["uuid"], []).append(order)
    duplicates = [u for u, orders in by_uuid.items() if len(orders) > 1]
    missing = [u for u in uuids if u not in by_uuid]
    expected_qty = sum(sent.values())
    total = sum(o["amount_total"] for o in stored)
    qty_left = head.call("product.product", "read", [[product_id], ["qty_available"]], {},
                         {**ctx, "warehouse_id": warehouse["id"]})[0]["qty_available"]
    check(f"{len(uuids)} orders sent, {len(stored)} stored: no duplicate", not duplicates, duplicates[:3])
    check("no order lost", not missing, missing[:3])
    check("amounts match", abs(total - 1000 * expected_qty) < 0.01, f"{total} != {1000 * expected_qty}")
    check("stock moved exactly once per order", abs((start_qty - qty_left) - expected_qty) < 0.001,
          f"{start_qty - qty_left} != {expected_qty}")
    check("all orders paid or posted", all(o["state"] in ("paid", "done", "invoiced") for o in stored))
    check("the dashboard answered during the load", len(dash_times) > 0)

    # a cashier signs in with the PIN: only the orders of the own legal entity are visible
    if users.get("BILLO_CASHIER_PIN") and users.get("BILLO_CASHIER_DEVICE"):
        cashier = Client(args.url, args.db)
        session = cashier.pin_login(users["BILLO_CASHIER_DEVICE"], users["BILLO_CASHIER_PIN"])
        allowed = [int(c) for c in session["user_companies"]["allowed_companies"]]
        seen = cashier.call("pos.order", "search_count", [[["uuid", "in", uuids]]], {},
                            {"allowed_company_ids": allowed})
        if company_id in allowed:
            print(f"[INFO] the cashier works in this legal entity and sees {seen} of these orders")
        else:
            check("no permission leak: a cashier of another legal entity sees 0 of these orders", seen == 0, seen)
        try:
            leaked = cashier.call("pos.order", "search_count", [[["uuid", "in", uuids]]], {},
                                  {"allowed_company_ids": [company_id]})
            check("no permission leak: a foreign company id in the request is refused",
                  company_id in allowed or leaked == 0, leaked)
        except RpcError as error:
            check("no permission leak: a foreign company id in the request is refused", True)
            print(f"       ({str(error)[:90]})")

    calls = len(sync_times) + len(errors)
    print()
    print(f"desks: {args.desks}, orders: {len(uuids)}, time: {elapsed:.1f} s, "
          f"throughput: {len(sync_times) / elapsed:.1f} sync/s")
    print(f"order sync: p50 {pct(sync_times, 50) * 1000:.0f} ms, p95 {pct(sync_times, 95) * 1000:.0f} ms, "
          f"p99 {pct(sync_times, 99) * 1000:.0f} ms, max {max(sync_times or [0]) * 1000:.0f} ms")
    if dash_times:
        print(f"dashboard: {len(dash_times)} calls, p50 {pct(dash_times, 50) * 1000:.0f} ms, "
              f"p95 {pct(dash_times, 95) * 1000:.0f} ms, p99 {pct(dash_times, 99) * 1000:.0f} ms")
    print(f"errors: {len(errors)} of {calls} ({(len(errors) / calls * 100 if calls else 0):.2f}%)"
          + (f" — first: {errors[0]}" if errors else ""))
    print(f"parallel duplicate: {len(conflicts)} refused by the unique order id, stored once"
          + (f" — {conflicts[0][:120]}" if conflicts else ""))
    check("error ratio below 1%", calls and len(errors) / calls < 0.01, f"{len(errors)}/{calls}")
    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
