#!/usr/bin/env python3
"""Billo SaaS stress test: many firms, several cash desks each, all selling at once.

Run it against a DISPOSABLE stack only (its own PostgreSQL), never a server with customers:
it creates products, cash desks and thousands of sales in every firm it is given.

    scripts/saas/stress.py --secrets <stack>/secrets/tenants --firms 20 --desks 5 \
        --phases 180:20,180:5 --containers billo-stress-odoo-1,billo-stress-postgres-1

Every firm is a tenant made by ``tenant.sh create`` (its administrator's sign-in is read from
``<secrets>/<code>.env`` and never printed). For each firm the script prepares products and
cash desks (once), then every desk:

  * signs in with a session of its own and loads the cash desk data (what a browser does
    when the cashier opens the screen): all desks at the same moment, the morning rush;
  * sells: one order with 1-4 lines every ``interval`` seconds on average, sent the way the
    cash screen sends it (``pos.order.sync_from_ui``);
  * every 45 s asks for product changes (the fallback poll of the cash screen).

One manager per firm keeps the dashboard open (a refresh every 5 s).

A phase is ``seconds:interval``; ``180:20,180:5`` = 3 minutes with a sale every 20 s per desk,
then 3 minutes with a sale every 5 s per desk.

Measured: p50 / p95 / p99 / max per kind of call and phase, errors, sales per second, CPU and
memory of the containers, PostgreSQL connections. Checked at the end: every acknowledged sale
is stored exactly once in its own firm and in no other firm.

Only the Python standard library is used.
"""
import argparse
import gzip
import http.client
import json
import pathlib
import random
import subprocess
import sys
import threading
import time
import uuid

failures = []
lock = threading.Lock()


def check(label, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}{(' — ' + str(detail)) if detail else ''}", flush=True)
    if not ok:
        failures.append(label)


def read_env(path):
    values = {}
    for line in pathlib.Path(path).read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.startswith("#"):
            values[key.strip()] = value.strip()
    return values


class RpcError(Exception):
    pass


class Client:
    """One browser: a kept connection and a session cookie of its own."""

    def __init__(self, connect, host, db):
        self.connect, self.host, self.db = connect, host, db
        self.conn = None
        self.cookie = ""
        self.context = {}

    def _request(self, path, body, timeout):
        if self.conn is None:
            address, _, port = self.connect.partition(":")
            self.conn = http.client.HTTPConnection(address, int(port or 80), timeout=timeout)
        headers = {"Content-Type": "application/json", "Host": self.host, "Accept-Encoding": "gzip"}
        if self.cookie:
            headers["Cookie"] = self.cookie
        self.conn.request("POST", path, body=body, headers=headers)
        response = self.conn.getresponse()
        data = response.read()
        for header, value in response.getheaders():
            if header.lower() == "set-cookie" and value.startswith("session_id="):
                self.cookie = value.split(";", 1)[0]
        if response.getheader("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
        if response.status != 200:
            raise RpcError(f"HTTP {response.status}")
        return data

    def rpc(self, path, params, timeout=180):
        body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}).encode()
        try:
            data = self._request(path, body, timeout)
        except (http.client.HTTPException, OSError) as error:
            # a kept connection the server closed meanwhile: one new connection, as a browser does
            self.close()
            if isinstance(error, TimeoutError):
                raise RpcError("timeout") from None
            try:
                data = self._request(path, body, timeout)
            except (http.client.HTTPException, OSError) as again:
                self.close()
                raise RpcError(f"connection: {type(again).__name__}") from None
        answer = json.loads(data)
        if answer.get("error"):
            detail = answer["error"].get("data") or {}
            raise RpcError((detail.get("name") or "") + ": " + str(detail.get("message") or answer["error"].get("message"))[:160])
        return answer.get("result")

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            finally:
                self.conn = None

    def login(self, login, password):
        info = self.rpc("/web/session/authenticate", {"db": self.db, "login": login, "password": password})
        if not info or not info.get("uid"):
            raise RpcError("sign-in refused")
        self.context = {"allowed_company_ids": [info["user_companies"]["current_company"]]}
        return info

    def call(self, model, method, args=None, kwargs=None):
        kwargs = dict(kwargs or {})
        kwargs["context"] = dict(self.context, **kwargs.get("context", {}))
        return self.rpc(f"/web/dataset/call_kw/{model}/{method}",
                        {"model": model, "method": method, "args": args or [], "kwargs": kwargs})


def pct(values, p):
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def line(label, values):
    if not values:
        return f"  {label:<34} —"
    return (f"  {label:<34} n={len(values):<6} p50={pct(values, 50):6.2f}s  p95={pct(values, 95):6.2f}s  "
            f"p99={pct(values, 99):6.2f}s  max={max(values):6.2f}s")


# ---------------------------------------------------------------------------- setup
PRODUCTS = 12


def prepare_firm(args, code):
    """Products, stock and cash desks of one firm; safe to repeat."""
    creds = read_env(pathlib.Path(args.secrets) / f"{code}.env")
    head = Client(args.connect, args.host % code, f"tenant_{code}")
    info = head.login(creds["ADMIN_LOGIN"], creds["ADMIN_PASSWORD"])
    company_id = info["user_companies"]["current_company"]
    warehouse = head.call("stock.warehouse", "search_read", [[["company_id", "=", company_id]]],
                          {"fields": ["id"], "limit": 1})
    warehouse_id = warehouse[0]["id"] if warehouse else False
    products = []
    for n in range(PRODUCTS):
        created = head.call("billo.catalog", "quick_create", [
            {"name": f"Stress mahsulot {n + 1:02d}", "list_price": 1000 * (n + 1), "is_storable": True,
             "barcode": f"29{int(code[len(args.prefix):]):04d}{n:06d}"}], {"request_key": f"stress-product-{n}"})
        products.append({"id": created["product"]["id"], "price": 1000 * (n + 1)})
    head.call("product.product", "write", [[p["id"] for p in products], {"available_in_pos": True, "taxes_id": [[5, 0, 0]]}])
    desks = []
    for n in range(args.desks):
        name = f"Stress kassa {n + 1}"
        found = head.call("pos.config", "search_read", [[["name", "=", name], ["company_id", "=", company_id]]],
                          {"fields": ["id"], "limit": 1})
        desk_id = found[0]["id"] if found else head.call("billo.pos", "save_cash_desk", [False, {
            "name": name, "company_id": company_id, "warehouse_id": warehouse_id}])["id"]
        config = head.call("pos.config", "read", [[desk_id], ["payment_method_ids", "pricelist_id"]])[0]
        methods = head.call("pos.payment.method", "read", [config["payment_method_ids"], ["is_cash_count"]])
        cash = next(m["id"] for m in methods if m["is_cash_count"])
        open_session = head.call("pos.session", "search_read", [[["config_id", "=", desk_id], ["state", "!=", "closed"]]],
                                 {"fields": ["id"], "limit": 1})
        session_id = open_session[0]["id"] if open_session else head.call("pos.session", "create", [{"config_id": desk_id}])
        desks.append({"config": desk_id, "session": session_id, "cash": cash,
                      "pricelist": (config["pricelist_id"] or [False])[0]})
    if not warehouse_id:  # the first cash desk of a firm without a warehouse made one
        warehouse_id = head.call("stock.warehouse", "search_read", [[["company_id", "=", company_id]]],
                                 {"fields": ["id"], "limit": 1})[0]["id"]
    head.call("billo.inventory", "create_receipt", [warehouse_id, [{"product_id": p["id"], "qty": 1000000} for p in products]],
              {"request_key": "stress-receipt-1"})
    head.close()
    return {"code": code, "company": company_id, "products": products, "desks": desks,
            "login": creds["ADMIN_LOGIN"], "password": creds["ADMIN_PASSWORD"]}


# ---------------------------------------------------------------------------- load
class Run:
    def __init__(self, args, firms):
        self.args, self.firms = args, firms
        self.phase = "open"
        self.times = {}          # (phase, kind) -> [seconds]
        self.errors = {}         # (phase, kind) -> {message: count}
        self.sent = {f["code"]: [] for f in firms}   # acknowledged order uuids
        self.stop = threading.Event()
        self.samples = []        # (time, container, cpu %, memory MiB)
        self.connections = []

    def timed(self, kind, function):
        phase = self.phase
        started = time.perf_counter()
        try:
            result = function()
        except RpcError as error:
            with lock:
                bucket = self.errors.setdefault((phase, kind), {})
                bucket[str(error)[:140]] = bucket.get(str(error)[:140], 0) + 1
            return None, False
        with lock:
            self.times.setdefault((phase, kind), []).append(time.perf_counter() - started)
        return result, True

    def order(self, firm, desk, rng):
        lines, total = [], 0
        for product in rng.sample(firm["products"], rng.randint(1, 4)):
            qty = rng.randint(1, 3)
            amount = product["price"] * qty
            total += amount
            lines.append([0, 0, {"uuid": str(uuid.uuid4()), "product_id": product["id"], "qty": qty,
                                 "price_unit": product["price"], "price_subtotal": amount,
                                 "price_subtotal_incl": amount, "discount": 0, "tax_ids": [[6, 0, []]]}])
        return {"uuid": str(uuid.uuid4()), "session_id": desk["session"], "company_id": firm["company"],
                "pricelist_id": desk["pricelist"], "state": "paid", "amount_total": total, "amount_tax": 0,
                "amount_paid": total, "amount_return": 0, "lines": lines,
                "payment_ids": [[0, 0, {"uuid": str(uuid.uuid4()), "amount": total, "payment_method_id": desk["cash"]}]]}

    def desk(self, firm, desk, barrier, seed):
        rng = random.Random(seed)
        client = Client(self.args.connect, self.args.host % firm["code"], f"tenant_{firm['code']}")
        barrier.wait()
        _, ok = self.timed("sign-in", lambda: client.login(firm["login"], firm["password"]))
        if ok:
            self.timed("open cash desk (load data)", lambda: client.call("pos.session", "load_data", [[desk["session"]], []]))
        since, last_poll = None, time.monotonic()
        self.opened.wait()
        while not self.stop.is_set():
            interval = self.interval
            if self.stop.wait(rng.uniform(0.5, 1.5) * interval):
                break
            if not client.cookie:
                self.timed("sign-in", lambda: client.login(firm["login"], firm["password"]))
                continue
            payload = self.order(firm, desk, rng)
            _, ok = self.timed("sale", lambda: client.call("pos.order", "sync_from_ui", [[payload]]))
            if ok:
                with lock:
                    self.sent[firm["code"]].append(payload["uuid"])
            if time.monotonic() - last_poll >= 45:
                last_poll = time.monotonic()
                changes, ok = self.timed("product changes poll", lambda: client.call("billo.live", "pos_changes", [desk["config"], since]))
                if ok:
                    since = changes["now"]
        client.close()

    def manager(self, firm, barrier):
        client = Client(self.args.connect, self.args.host % firm["code"], f"tenant_{firm['code']}")
        barrier.wait()
        try:
            client.login(firm["login"], firm["password"])
        except RpcError:
            return
        self.opened.wait()
        while not self.stop.wait(5):
            self.timed("dashboard", lambda: client.call("billo.dashboard", "get_data", [], {"period": "today"}))
        client.close()

    def sampler(self):
        containers = [c for c in self.args.containers.split(",") if c]
        postgres = next((c for c in containers if "postgres" in c), None)
        while not self.stop.wait(5):
            if not containers:
                continue
            out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}", *containers],
                                 capture_output=True, text=True, timeout=30).stdout
            now = time.monotonic()
            for row in out.splitlines():
                name, cpu, memory = row.split("|")
                used = memory.split("/")[0].strip()
                number = float("".join(ch for ch in used if ch.isdigit() or ch == "."))
                self.samples.append((now, name, float(cpu.rstrip("%")), number * 1024 if "GiB" in used else number))
            if postgres:
                count = subprocess.run(["docker", "exec", postgres, "sh", "-c",
                                        'psql -U "$POSTGRES_USER" -d postgres -Atc "select count(*) from pg_stat_activity where datname is not null"'],
                                       capture_output=True, text=True, timeout=30).stdout.strip()
                if count.isdigit():
                    self.connections.append(int(count))

    def go(self):
        args = self.args
        threads = []
        total = sum(len(f["desks"]) for f in self.firms) + len(self.firms)
        barrier = threading.Barrier(total)
        self.opened = threading.Event()
        self.interval = args.phases[0][1]
        seed = 0
        for firm in self.firms:
            for desk in firm["desks"]:
                seed += 1
                threads.append(threading.Thread(target=self.desk, args=(firm, desk, barrier, seed), daemon=True))
            threads.append(threading.Thread(target=self.manager, args=(firm, barrier), daemon=True))
        sampler = threading.Thread(target=self.sampler, daemon=True)
        sampler.start()
        for thread in threads:
            thread.start()
        # the morning rush: every desk signs in and loads its data at the same moment
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            with lock:
                done = len(self.times.get(("open", "open cash desk (load data)"), [])) + sum(
                    sum(v.values()) for (p, _k), v in self.errors.items() if p == "open")
            if done >= total - len(self.firms):
                break
            time.sleep(1)
        print(f"all cash desks opened ({done} of {total - len(self.firms)} answered)", flush=True)
        report = []
        for number, (seconds, interval) in enumerate(args.phases, 1):
            self.interval = interval
            self.phase = f"phase {number}: a sale every {interval:g} s per desk, {seconds} s"
            before = sum(len(v) for v in self.sent.values())
            started = time.monotonic()
            self.opened.set()
            time.sleep(seconds)
            sold = sum(len(v) for v in self.sent.values()) - before
            report.append((self.phase, sold, sold / (time.monotonic() - started), started, time.monotonic()))
            print(f"{self.phase}: {sold} sales", flush=True)
        self.phase = "closing"
        self.stop.set()
        for thread in threads:
            thread.join(timeout=240)
        sampler.join(timeout=60)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--connect", default="127.0.0.1:8090", help="host:port of Odoo")
    parser.add_argument("--host", default="%s.localhost:8090", help="Host header of a firm, %%s = code")
    parser.add_argument("--secrets", required=True, help="folder of the firms' <code>.env files")
    parser.add_argument("--firms", type=int, default=20)
    parser.add_argument("--desks", type=int, default=5)
    parser.add_argument("--prefix", default="s", help="firm codes are <prefix>01, <prefix>02, …")
    parser.add_argument("--phases", default="180:20,180:5", help="seconds:interval[,seconds:interval…]")
    parser.add_argument("--containers", default="", help="containers to watch with docker stats")
    parser.add_argument("--setup-only", action="store_true")
    parser.add_argument("--out", default="", help="write the numbers to this JSON file")
    args = parser.parse_args()
    args.phases = [(int(p.split(":")[0]), float(p.split(":")[1])) for p in args.phases.split(",")]
    codes = [f"{args.prefix}{n:02d}" for n in range(1, args.firms + 1)]

    print(f"setup: {len(codes)} firms, {args.desks} cash desks each", flush=True)
    started = time.monotonic()
    firms, problems = [], []
    for code in codes:
        try:
            firms.append(prepare_firm(args, code))
        except (RpcError, OSError, KeyError, StopIteration) as error:
            problems.append(f"{code}: {type(error).__name__} {error}"[:200])
    check(f"{len(codes)} firms prepared: products, stock, {args.desks} cash desks each", not problems, "; ".join(problems[:3]))
    print(f"setup took {time.monotonic() - started:.0f} s", flush=True)
    if args.setup_only or not firms:
        return 1 if failures else 0

    run = Run(args, firms)
    report = run.go()
    desks = sum(len(f["desks"]) for f in firms)

    print("\n== response times")
    kinds = ["sign-in", "open cash desk (load data)", "sale", "product changes poll", "dashboard"]
    for phase in ["open"] + [r[0] for r in report]:
        print(phase)
        for kind in kinds:
            if (phase, kind) in run.times:
                print(line(kind, run.times[(phase, kind)]))
    print("\n== throughput")
    for phase, sold, rate, _s, _e in report:
        print(f"  {phase}: {sold} sales, {rate:.1f} per second ({rate * 3600:.0f} per hour)")
    print("\n== errors")
    total_errors = sum(sum(v.values()) for v in run.errors.values())
    total_calls = total_errors + sum(len(v) for v in run.times.values())
    for (phase, kind), bucket in sorted(run.errors.items()):
        for message, count in sorted(bucket.items(), key=lambda kv: -kv[1])[:4]:
            print(f"  {count:>5} × [{phase.split(':')[0]}] {kind}: {message}")
    print(f"  total: {total_errors} of {total_calls} calls ({100 * total_errors / max(total_calls, 1):.2f}%)")
    print("\n== server")
    for name in sorted({s[1] for s in run.samples}):
        for phase, _sold, _rate, start, end in report:
            rows = [s for s in run.samples if s[1] == name and start <= s[0] <= end]
            if rows:
                print(f"  {name} [{phase.split(':')[0]}]: CPU avg {sum(r[2] for r in rows) / len(rows):.0f}% max {max(r[2] for r in rows):.0f}%, "
                      f"memory max {max(r[3] for r in rows):.0f} MiB")
    if run.connections:
        print(f"  PostgreSQL connections: max {max(run.connections)}")

    print("\n== checks")
    sales = [t for (p, k), v in run.times.items() if k == "sale" for t in v]
    check(f"{desks} cash desks in {len(firms)} firms sold at the same time", len(sales) > 0 and desks == len(firms) * args.desks)
    check("no failed call", total_errors == 0, f"{total_errors} of {total_calls}")
    check("95% of the sales are saved within 2 s", pct(sales, 95) <= 2.0, f"p95 = {pct(sales, 95):.2f} s")
    stored_ok, foreign = True, 0
    detail = []
    for index, firm in enumerate(firms):
        head = Client(args.connect, args.host % firm["code"], f"tenant_{firm['code']}")
        try:
            head.login(firm["login"], firm["password"])
            mine = run.sent[firm["code"]]
            stored = head.call("pos.order", "search_count", [[["uuid", "in", mine]]]) if mine else 0
            other = run.sent[firms[(index + 1) % len(firms)]["code"]]
            foreign += head.call("pos.order", "search_count", [[["uuid", "in", other]]]) if other and len(firms) > 1 else 0
            if stored != len(mine):
                stored_ok = False
                detail.append(f"{firm['code']}: {stored} of {len(mine)}")
        except RpcError as error:
            stored_ok = False
            detail.append(f"{firm['code']}: {error}"[:80])
        head.close()
    check("every acknowledged sale is stored exactly once in its own firm", stored_ok, "; ".join(detail[:4]))
    check("no sale of one firm is in another firm", foreign == 0, foreign or "")

    if args.out:
        pathlib.Path(args.out).write_text(json.dumps({
            "firms": len(firms), "desks": desks,
            "phases": [{"phase": p, "sales": s, "per_second": round(r, 2)} for p, s, r, _a, _b in report],
            "times": {f"{p} | {k}": {"n": len(v), "p50": round(pct(v, 50), 3), "p95": round(pct(v, 95), 3),
                                    "p99": round(pct(v, 99), 3), "max": round(max(v), 3)} for (p, k), v in run.times.items()},
            "errors": {f"{p} | {k}": v for (p, k), v in run.errors.items()},
            "connections_max": max(run.connections or [0]), "failures": failures}, indent=1))
    print(f"\nRESULT: {'OK' if not failures else str(len(failures)) + ' check(s) failed'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
