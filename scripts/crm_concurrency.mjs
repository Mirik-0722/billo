// B06 acceptance: two cash desks register the same phone at the same time
// -> one customer profile. Runs against the TEST server only (default 8071).
//   node scripts/crm_concurrency.mjs [--url http://127.0.0.1:8071]
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = Object.fromEntries(process.argv.slice(2).join(" ").split("--").filter(Boolean).map((a) => a.trim().split(/\s+/)));
const BASE = args.url || "http://127.0.0.1:8071";
const env = Object.fromEntries(
    readFileSync(join(ROOT, ".env.test-users"), "utf8").split("\n")
        .filter((l) => l.includes("=") && !l.startsWith("#"))
        .map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)])
);

/** PIN sign-in like a cash desk: device cookie + personal PIN (no password). */
async function session(prefix) {
    const device = `billo_device=${env[prefix + "_DEVICE"]}`;
    const cookies = (res, jar) => {
        for (const c of res.headers.getSetCookie()) {
            const [pair] = c.split(";");
            jar[pair.slice(0, pair.indexOf("="))] = pair.slice(pair.indexOf("=") + 1);
        }
        return jar;
    };
    const jar = {};
    const header = () => [device, ...Object.entries(jar).map(([k, v]) => `${k}=${v}`)].join("; ");
    let res = await fetch(`${BASE}/web/login/pin?db=${env.TEST_DB}`, { headers: { Cookie: device }, redirect: "manual" });
    cookies(res, jar);
    if (res.status >= 300 && res.status < 400) {
        res = await fetch(new URL(res.headers.get("location"), BASE), { headers: { Cookie: header() }, redirect: "manual" });
        cookies(res, jar);
    }
    const html = await res.text();
    const csrf = html.split('name="csrf_token" value="')[1]?.split('"')[0];
    if (!csrf) throw new Error(`${prefix}: PIN page without form (device not registered?)`);
    res = await fetch(`${BASE}/web/login/pin`, {
        method: "POST",
        headers: { Cookie: header(), "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ pin: env[prefix + "_PIN"], csrf_token: csrf }),
        redirect: "manual",
    });
    cookies(res, jar);
    if (res.status < 300 || res.status >= 400) throw new Error(`${prefix}: PIN sign-in refused`);
    const company = Number(jar.cids?.split(/[-,]/)[0]);
    return { cookie: header(), company };
}

async function call(s, method, params) {
    const res = await fetch(`${BASE}/web/dataset/call_kw/billo.crm/${method}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Cookie: s.cookie },
        body: JSON.stringify({ jsonrpc: "2.0", params: { model: "billo.crm", method, args: params, kwargs: { context: { allowed_company_ids: [s.company] } } } }),
    });
    const body = await res.json();
    if (body.error) throw new Error(body.error.data?.message || body.error.message);
    return body.result;
}

const a = await session("BILLO_CASHIER");
const b = await session("BILLO_MANAGER");
const phone = `99 ${String(Date.now()).slice(-7, -4)} ${String(Date.now()).slice(-4, -2)} ${String(Date.now()).slice(-2)}`;
const N = 6;
const results = await Promise.all(
    Array.from({ length: N }, (_, i) => call(i % 2 ? b : a, "register_customer", [phone, `Parallel Mijoz ${i}`]))
);
const ids = new Set(results.map((r) => r.id));
const created = results.filter((r) => r.created).length;
const ok = ids.size === 1 && created === 1;
console.log(`${ok ? "[PASS]" : "[FAIL]"} ${N} parallel registrations of ${phone}: ${ids.size} profile(s), created=${created}`);
process.exit(ok ? 0 : 1);
