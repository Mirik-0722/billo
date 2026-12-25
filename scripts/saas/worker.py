#!/usr/bin/env python3
"""Billo SaaS worker: runs on the server what the platform panel queued.

The panel (admin.<domain>, page "Firms") never creates or copies databases
itself. It queues a job; this worker takes the jobs one by one, runs
``scripts/saas/tenant.sh`` and reports the result.

    scripts/saas/worker.py            run until stopped (Ctrl+C)
    scripts/saas/worker.py --once     do what is queued now, then exit

Settings come from ``secrets/platform-worker.env`` (written by
``scripts/saas/platform.sh init``) or from the environment:

    BILLO_PLATFORM_URL      address of the panel, e.g. https://admin.billo.uz
    BILLO_PLATFORM_CONNECT  optional host:port of Odoo itself to connect to instead, plain HTTP
                            (127.0.0.1:8069 on the server: no proxy in between)
    BILLO_WORKER_TOKEN      the worker token
    BILLO_URL_TEMPLATE      address of a firm, %s = code
    BILLO_COMPOSE_DIR       folder of docker-compose.yml, secrets/ and backups/ (default: this checkout)

Only the Python standard library is used. Passwords are never printed.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("BILLO_COMPOSE_DIR") or HERE.parents[1]).resolve()
TENANT_SH = HERE / "tenant.sh"
CODE_RE = re.compile(r"^[a-z][a-z0-9]{1,30}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TIMEOUTS = {"create": 45 * 60, "update": 45 * 60, "archive": 30 * 60, "backup": 30 * 60}
POLL_SECONDS = 3
OUTPUT_LIMIT = 1800


def log(text):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), text, flush=True)


def read_env(path):
    values = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() and not key.lstrip().startswith("#"):
                values[key.strip()] = value.strip()
    return values


def settings():
    cfg = read_env(ROOT / "secrets" / "platform-worker.env")
    for key in ("BILLO_PLATFORM_URL", "BILLO_PLATFORM_CONNECT", "BILLO_WORKER_TOKEN", "BILLO_URL_TEMPLATE"):
        if os.environ.get(key):
            cfg[key] = os.environ[key]
    if not cfg.get("BILLO_PLATFORM_URL") or not cfg.get("BILLO_WORKER_TOKEN"):
        sys.exit("no BILLO_PLATFORM_URL / BILLO_WORKER_TOKEN: run scripts/saas/platform.sh init first")
    return cfg


def call(cfg, route, params):
    """JSON-RPC call to the panel, signed with the worker token."""
    url = urllib.parse.urlsplit(cfg["BILLO_PLATFORM_URL"])
    headers = {"Content-Type": "application/json", "X-Billo-Worker-Token": cfg["BILLO_WORKER_TOKEN"]}
    target = cfg["BILLO_PLATFORM_URL"].rstrip("/")
    if cfg.get("BILLO_PLATFORM_CONNECT"):
        headers["Host"] = url.netloc
        # straight to Odoo on the loopback address: plain HTTP, whatever the public address uses
        target = f"http://{cfg['BILLO_PLATFORM_CONNECT']}"
    body = json.dumps({"jsonrpc": "2.0", "method": "call", "params": params}).encode()
    request = urllib.request.Request(target + route, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=60) as response:
        answer = json.loads(response.read().decode())
    if answer.get("error"):
        data = answer["error"].get("data") or {}
        raise RuntimeError(data.get("name") or answer["error"].get("message") or "panel error")
    return answer.get("result") or {}


def clean(output):
    """Readable tail of a command's output (docker's progress lines dropped)."""
    lines = [line.rstrip() for line in re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", output or "").splitlines()]
    lines = [line for line in lines if line.strip() and not re.match(r"^\s*(Container|Network|Volume) \S+ +\S+\s*$", line)]
    return "\n".join(lines)[-OUTPUT_LIMIT:]


def tenant_sh(args, cfg, kind, extra_env=None):
    env = dict(os.environ, BILLO_COMPOSE_DIR=str(ROOT))
    if cfg.get("BILLO_URL_TEMPLATE"):
        env["BILLO_URL_TEMPLATE"] = cfg["BILLO_URL_TEMPLATE"]
    env.update(extra_env or {})
    try:
        done = subprocess.run([str(TENANT_SH), *args], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              timeout=TIMEOUTS.get(kind, 15 * 60))
    except subprocess.TimeoutExpired:
        return False, "the action took too long and was stopped"
    return done.returncode == 0, clean(done.stdout)


def execute(job, cfg):
    """Run one job. Returns (ok, output, data)."""
    kind, code = job.get("kind"), job.get("code") or ""
    if kind == "sync":
        ok, output = tenant_sh(["list"], cfg, kind)
        found = []
        for line in output.splitlines():
            parts = line.split()
            if parts and parts[0].startswith("tenant_") and (len(parts) == 1 or parts[1] != "?"):
                found.append({"code": parts[0][len("tenant_"):], "state": parts[1] if len(parts) > 1 else "active"})
        return ok, "" if ok else output, {"tenants": found}
    if not CODE_RE.match(code):
        return False, "bad tenant code", {}
    if kind == "create":
        email = job.get("email") or ""
        if not EMAIL_RE.match(email):
            return False, "bad administrator e-mail", {}
        ok, output = tenant_sh(["create", code, email], cfg, kind, {"BILLO_COMPANY_NAME": (job.get("name") or "")[:80]})
        data = {}
        if ok:
            # handed to the panel once, for the operator to pass on; never printed here
            password = read_env(ROOT / "secrets" / "tenants" / f"{code}.env").get("ADMIN_PASSWORD")
            if password:
                data["password"] = password
        return ok, output, data
    if kind == "block":
        return (*tenant_sh(["block", code, (job.get("reason") or "")[:200]], cfg, kind), {})
    if kind == "unblock":
        return (*tenant_sh(["unblock", code], cfg, kind), {})
    if kind == "backup":
        ok, output = tenant_sh(["backup", code], cfg, kind)
        last = output.splitlines()[-1].strip() if output else ""
        return ok, output, {"backup_dir": last} if ok and last.startswith("backups/") else {}
    if kind == "archive":
        ok, output = tenant_sh(["archive", code], cfg, kind)
        found = re.search(r"^backup: (\S+)", output, re.M)
        return ok, output, {"backup_dir": found.group(1)} if ok and found else {}
    if kind == "update":
        ok, output = tenant_sh(["update", code], cfg, kind)
        return ok and "FAILED" not in output, output, {}
    return False, f"unknown action {kind!r}", {}


def main():
    once = "--once" in sys.argv[1:]
    cfg = settings()
    if not TENANT_SH.is_file():
        sys.exit(f"no {TENANT_SH}")
    log(f"worker started: panel {cfg['BILLO_PLATFORM_URL']}, compose folder {ROOT}")
    reset, connected = True, None
    while True:
        try:
            job = call(cfg, "/billo/platform/worker/claim", {"reset": reset}).get("job")
            reset = False
            if connected is not True:
                connected = True
                log("connected to the panel")
        except (urllib.error.URLError, OSError, RuntimeError, ValueError) as error:
            if connected is not False:
                connected = False
                log(f"panel not reachable ({error}); trying again")
            if once:
                sys.exit(1)
            time.sleep(10)
            continue
        if not job:
            if once:
                return
            time.sleep(POLL_SECONDS)
            continue
        label = f"job {job.get('id')} {job.get('kind')} {job.get('code') or ''}".strip()
        log(f"{label}: started")
        try:
            ok, output, data = execute(job, cfg)
        except Exception as error:  # the job must always get an answer
            ok, output, data = False, f"worker error: {error}", {}
        log(f"{label}: {'ok' if ok else 'FAILED'}")
        for attempt in range(5):
            try:
                call(cfg, "/billo/platform/worker/done", {"job_id": job.get("id"), "ok": ok, "output": output, "data": data})
                break
            except (urllib.error.URLError, OSError, RuntimeError, ValueError) as error:
                log(f"{label}: result not delivered ({error}), attempt {attempt + 1}")
                time.sleep(5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("worker stopped")
