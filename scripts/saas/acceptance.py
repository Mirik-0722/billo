#!/usr/bin/env python3
"""B13 acceptance: two tenants on one Odoo, chosen by the host name only.

Run with a SaaS-like server (dbfilter ^tenant_%d$, list_db False) on --url and two
tenants created by tenant.sh (their admin logins are read from secrets/tenants/).
Checks: a host opens only its database; a user of one tenant cannot sign in to or
read the other; the database manager is closed; blocking one tenant does not touch
the other; restoring one tenant does not change the other.
"""
import argparse
import http.cookiejar
import json
import pathlib
import subprocess
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
failures = []


def check(label, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}{(' — ' + detail) if detail and not ok else ''}")
    if not ok:
        failures.append(label)


def secrets(code):
    values = {}
    for line in (ROOT / "secrets" / "tenants" / f"{code}.env").read_text().splitlines():
        key, _, value = line.partition("=")
        values[key] = value
    return values


class Client:
    def __init__(self, base, host):
        self.base, self.host = base, host
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(self, path, data=None, follow=True):
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(self.base + path, data=body, headers={
            "Host": self.host, "Content-Type": "application/json"})
        opener = self.opener if follow else urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), NoRedirect())
        try:
            with opener.open(req, timeout=60) as resp:
                return resp.status, resp.read().decode("utf-8", "replace"), resp.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8", "replace"), error.headers

    def rpc(self, path, params):
        status, text, _ = self.request(path, {"jsonrpc": "2.0", "method": "call", "params": params})
        try:
            return json.loads(text)
        except ValueError:
            return {"error": {"message": f"HTTP {status}"}}

    def login(self, db, login, password):
        return self.rpc("/web/session/authenticate", {"db": db, "login": login, "password": password})

    def call(self, model, method, args, kwargs=None):
        return self.rpc(f"/web/dataset/call_kw/{model}/{method}",
                        {"model": model, "method": method, "args": args, "kwargs": kwargs or {}})

    def share_cookies_from(self, other):
        for cookie in other.jar:
            self.jar.set_cookie(cookie)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def tenant(cmd, *args):
    return subprocess.run([str(ROOT / "scripts/saas/tenant.sh"), cmd, *args], cwd=ROOT,
                          capture_output=True, text=True, check=True).stdout.strip()


def uid_of(result):
    return (result.get("result") or {}).get("uid")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8072")
    parser.add_argument("--domain", default="billo.test")
    parser.add_argument("--a", default="qa1")
    parser.add_argument("--b", default="qa2")
    args = parser.parse_args()
    a, b = secrets(args.a), secrets(args.b)
    db_a, db_b = a["DATABASE"], b["DATABASE"]
    host_a, host_b = f"{args.a}.{args.domain}", f"{args.b}.{args.domain}"

    # 1. the host chooses the database
    status, text, _ = Client(args.url, host_a).request("/web/login")
    check("host A opens the sign-in page", status == 200 and "csrf_token" in text, f"HTTP {status}")
    status, text, _ = Client(args.url, f"nobody.{args.domain}").request("/web/login", follow=False)
    check("unknown host gets no database", status != 200 or "csrf_token" not in text, f"HTTP {status}")
    status, text, _ = Client(args.url, host_a).request("/web/database/manager", follow=False)
    check("database manager is closed", status != 200 or "disabled" in text.lower(), f"HTTP {status}")
    status, text, _ = Client(args.url, host_a).request("/web/database/list", {"jsonrpc": "2.0", "params": {}})
    check("database list is closed", "tenant_" not in text, text[:120])

    # 2. users and data stay in their tenant
    ca = Client(args.url, host_a)
    check("admin A signs in on host A", bool(uid_of(ca.login(db_a, a["ADMIN_LOGIN"], a["ADMIN_PASSWORD"]))))
    cx = Client(args.url, host_b)
    check("admin A cannot sign in on host B", not uid_of(cx.login(db_b, a["ADMIN_LOGIN"], a["ADMIN_PASSWORD"])))
    check("host B refuses database A", not uid_of(Client(args.url, host_b).login(db_a, a["ADMIN_LOGIN"], a["ADMIN_PASSWORD"])))
    stolen = Client(args.url, host_b)
    stolen.share_cookies_from(ca)
    info = stolen.rpc("/web/session/get_session_info", {})
    check("the session of A is not valid on host B", not (info.get("result") or {}).get("uid"), json.dumps(info)[:160])
    created = ca.call("res.partner", "create", [{"name": "Only tenant A"}])
    check("tenant A writes its data", isinstance(created.get("result"), (int, list)))
    cb = Client(args.url, host_b)
    check("admin B signs in on host B", bool(uid_of(cb.login(db_b, b["ADMIN_LOGIN"], b["ADMIN_PASSWORD"]))))
    found = cb.call("res.partner", "search_count", [[["name", "=", "Only tenant A"]]])
    check("tenant B does not see the data of A", found.get("result") == 0, json.dumps(found)[:160])
    count_b = cb.call("res.partner", "search_count", [[]]).get("result")

    # 3. blocking A does not touch B
    tenant("block", args.a, "acceptance test")
    check("blocked tenant A cannot sign in", not uid_of(Client(args.url, host_a).login(db_a, a["ADMIN_LOGIN"], a["ADMIN_PASSWORD"])))
    info = ca.rpc("/web/session/get_session_info", {})
    check("the open session of A ends", not (info.get("result") or {}).get("uid"), json.dumps(info)[:160])
    check("tenant B still signs in", bool(uid_of(Client(args.url, host_b).login(db_b, b["ADMIN_LOGIN"], b["ADMIN_PASSWORD"]))))
    tenant("unblock", args.a)
    ca = Client(args.url, host_a)
    check("unblocked tenant A signs in again", bool(uid_of(ca.login(db_a, a["ADMIN_LOGIN"], a["ADMIN_PASSWORD"]))))

    # 4. restoring A does not touch B
    backup = tenant("backup", args.a).splitlines()[-1]
    ca.call("res.partner", "create", [{"name": "After the backup"}])
    tenant("restore", args.a, backup, "--yes")
    ca = Client(args.url, host_a)
    ca.login(db_a, a["ADMIN_LOGIN"], a["ADMIN_PASSWORD"])
    after = ca.call("res.partner", "search_count", [[["name", "=", "After the backup"]]]).get("result")
    kept = ca.call("res.partner", "search_count", [[["name", "=", "Only tenant A"]]]).get("result")
    check("restore brings A back to the backup", after == 0 and kept == 1, f"after={after} kept={kept}")
    cb = Client(args.url, host_b)
    cb.login(db_b, b["ADMIN_LOGIN"], b["ADMIN_PASSWORD"])
    check("restore of A does not change B", cb.call("res.partner", "search_count", [[]]).get("result") == count_b)

    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
