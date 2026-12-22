#!/usr/bin/env python3
"""T18: back up a database with its filestore, restore it as another database and check it.

    python3 scripts/restore_t18.py                       # billo_test -> billo_restore (default)

1. On the source server (test, 127.0.0.1:8071) the head creates a product with a
   picture and receives it (a stock document).
2. pg_dump + filestore archive into backups/t18/<time>/ (SHA256SUMS).
3. Restore as a NEW database (never over the source) with its own filestore.
4. A temporary Odoo on 127.0.0.1:8074 serves only the restored database: sign-in,
   the product, the same picture bytes and the stock document are checked.
Never run it with production as the target. Credentials come from .env.test-users.
"""
import argparse
import base64
import datetime
import hashlib
import pathlib
import subprocess
import sys
import time
import urllib.request
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from load_t17 import Client, check, env_users, failures  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
# 1×1 PNG, a real image file
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def sh(command, **kw):
    return subprocess.run(command, cwd=ROOT, shell=True, check=True, capture_output=True, text=True, **kw).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-url", default="http://127.0.0.1:8071")
    parser.add_argument("--source", default="billo_test")
    parser.add_argument("--target", default="billo_restore")
    parser.add_argument("--port", default="8074")
    args = parser.parse_args()
    if args.target in ("mirik0722", args.source) or not args.target.replace("_", "").isalnum():
        sys.exit("refused: the target must be a new database name")
    users = env_users()

    # 1. sample data on the source
    src = Client(args.source_url, args.source)
    info = src.login(users["BILLO_HEAD_LOGIN"], users["BILLO_HEAD_PASSWORD"])
    ctx = {"allowed_company_ids": [info["user_companies"]["current_company"]]}
    run = uuid.uuid4().hex[:6]
    product = src.call("billo.catalog", "quick_create", [{"name": f"T18 rasm {run}", "list_price": 5000,
                                                          "barcode": f"T18{run}"}],
                       {"request_key": str(uuid.uuid4())}, ctx)["product"]
    src.call("product.template", "write", [[product["template_id"]], {"image_1920": base64.b64encode(PNG).decode()}], {}, ctx)
    warehouse = src.call("stock.warehouse", "search_read", [[["company_id", "=", ctx["allowed_company_ids"][0]]]],
                         {"fields": ["id"], "limit": 1}, ctx)[0]
    receipt = src.call("billo.inventory", "create_receipt", [warehouse["id"], [{"product_id": product["id"], "qty": 7}]],
                       {"request_key": str(uuid.uuid4())}, ctx)
    original = src.call("product.template", "read", [[product["template_id"]], ["image_1920"]], {}, ctx)[0]["image_1920"]
    digest = hashlib.sha256(base64.b64decode(original)).hexdigest()

    # 2. backup
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = ROOT / "backups" / "t18" / stamp
    folder.mkdir(parents=True, mode=0o700)
    started = time.time()
    sh(f"docker compose exec -T postgres sh -c 'pg_dump -U \"$POSTGRES_USER\" -Fc {args.source}' > {folder}/{args.source}.dump")
    sh(f"docker compose run --rm --no-deps -T --entrypoint sh odoo -c "
       f"'cd /var/lib/odoo/filestore && tar -czf - {args.source}' > {folder}/filestore.tgz")
    sh(f"cd {folder} && shasum -a 256 ./* > SHA256SUMS")
    backup_seconds = time.time() - started
    size = sum(p.stat().st_size for p in folder.iterdir()) / 1024 / 1024

    # 3. restore as a new database + filestore
    started = time.time()
    exists = sh(f"docker compose exec -T postgres sh -c \"psql -U \\$POSTGRES_USER -d postgres -At -c \\\"SELECT 1 FROM pg_database WHERE datname = '{args.target}'\\\"\"").strip()
    if exists:
        sys.exit(f"refused: {args.target} already exists (restore never overwrites)")
    sh(f"cd {folder} && shasum -a 256 -c SHA256SUMS")
    sh(f"docker compose exec -T postgres sh -c 'createdb -U \"$POSTGRES_USER\" -O odoo {args.target}'")
    sh(f"docker compose exec -T postgres sh -c 'pg_restore -U \"$POSTGRES_USER\" --no-owner --role=odoo -d {args.target}' < {folder}/{args.source}.dump")
    sh(f"docker compose run --rm --no-deps -T --entrypoint sh odoo -c "
       f"'mkdir -p /tmp/r && cd /tmp/r && tar -xzf - && [ ! -e /var/lib/odoo/filestore/{args.target} ] && "
       f"mv /tmp/r/{args.source} /var/lib/odoo/filestore/{args.target}' < {folder}/filestore.tgz")
    restore_seconds = time.time() - started

    # 4. a temporary server for the restored database only
    name = f"billo-restore-{run}"
    sh(f"docker compose run -d --name {name} --no-deps -p 127.0.0.1:{args.port}:8069 --entrypoint sh odoo -c "
       f"'umask 077; cp /etc/odoo/odoo.conf /tmp/o.conf; sed -i \"/^db_name/d;/^dbfilter/d\" /tmp/o.conf; "
       f"printf \"db_password = %s\\n\" \"$PASSWORD\" >> /tmp/o.conf; "
       f"exec odoo -c /tmp/o.conf -d {args.target} --db-filter=^{args.target}$ --max-cron-threads=0'")
    try:
        url = f"http://127.0.0.1:{args.port}"
        for _ in range(90):
            try:
                urllib.request.urlopen(url + "/web/login", timeout=5)
                break
            except Exception:
                time.sleep(1)
        dst = Client(url, args.target)
        dst.login(users["BILLO_HEAD_LOGIN"], users["BILLO_HEAD_PASSWORD"])
        check("sign-in works on the restored database", True)
        found = dst.call("billo.catalog", "search_products", [], {"query": f"T18{run}"}, ctx)
        check("the product is there", found["total"] == 1)
        image = dst.call("product.template", "read", [[product["template_id"]], ["image_1920"]], {}, ctx)[0]["image_1920"]
        check("the picture comes from the restored filestore, same bytes",
              bool(image) and hashlib.sha256(base64.b64decode(image)).hexdigest() == digest)
        with dst.opener.open(f"{url}/web/image/product.template/{product['template_id']}/image_128", timeout=30) as resp:
            check("the picture is served over HTTP", resp.status == 200 and resp.headers.get_content_type().startswith("image/"))
        document = dst.call("billo.inventory", "get_document", [receipt["id"]], {}, ctx)
        check("the stock document and its lines are there", document["lines"][0]["quantity"] == 7)
        stock = dst.call("billo.inventory", "get_stock", [warehouse["id"]], {"query": f"T18{run}"}, ctx)
        check("the stock is there", stock["records"] and stock["records"][0]["on_hand"] == 7)
    finally:
        sh(f"docker stop {name} && docker rm {name}")

    print(f"\nbackup: {backup_seconds:.0f} s, {size:.0f} MB in {folder.relative_to(ROOT)}; restore: {restore_seconds:.0f} s")
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
