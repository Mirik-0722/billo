// B08 acceptance: a customer has 10 000 points; two cash desks of different
// cashiers try to spend 8 000 each at the same moment -> only one succeeds.
// Runs against the TEST server only (default 8071).
//   node scripts/loyalty_concurrency.mjs [--url http://127.0.0.1:8071]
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

/** Email + password sign-in (head of the network). */
async function passwordSession(prefix) {
    const res = await fetch(`${BASE}/web/session/authenticate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jsonrpc: "2.0", params: { db: env.TEST_DB, login: env[prefix + "_LOGIN"], password: env[prefix + "_PASSWORD"] } }),
    });
    const body = await res.json();
    if (body.error || !body.result?.uid) throw new Error(`${prefix}: sign-in refused`);
    const sid = res.headers.getSetCookie().map((c) => c.split(";")[0]).find((c) => c.startsWith("session_id="));
    return { cookie: sid, company: body.result.user_companies?.current_company || null };
}

async function call(s, model, method, params) {
    const context = s.company ? { allowed_company_ids: [s.company] } : {};
    const res = await fetch(`${BASE}/web/dataset/call_kw/${model}/${method}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Cookie: s.cookie },
        body: JSON.stringify({ jsonrpc: "2.0", params: { model, method, args: params, kwargs: { context } } }),
    });
    const body = await res.json();
    if (body.error) throw new Error(body.error.data?.message || body.error.message);
    return body.result;
}

const head = await passwordSession("BILLO_HEAD");
const a = await session("BILLO_CASHIER");
const b = await session("BILLO_MANAGER");
const stamp = String(Date.now());
const phone = `99 ${stamp.slice(-7, -4)} ${stamp.slice(-4, -2)} ${stamp.slice(-2)}`;
const customer = await call(head, "billo.crm", "register_customer", [phone, "Bonus Parallel Mijoz"]);
let card = await call(head, "billo.loyalty", "get_customer", [phone]);
await call(head, "billo.loyalty", "adjust", [customer.id, 10000 - card.balance, "parallel test", `parallel-${stamp}`]);
const desk = async (s) => {
    const found = (await call(s, "pos.config", "search_read", [[["company_id", "=", s.company]], ["id"]]))[0]?.id;
    if (found) return found;
    // the branch of this PIN user has no cash desk yet: the head adds one
    const headAll = { ...head, company: null };
    const wh = (await call(headAll, "stock.warehouse", "search_read", [[["company_id", "=", s.company]], ["id"]]))[0]?.id || false;
    return (await call(headAll, "billo.pos", "save_cash_desk", [false, { name: "Parallel Kassa", company_id: s.company, warehouse_id: wh }])).id;
};
const deskA = await desk(a);
const deskB = await desk(b);
if (!deskA || !deskB) throw new Error(`no cash desk for the PIN users: ${a.company}=${deskA} ${b.company}=${deskB}`);
const attempt = (s, deskId, i) => call(s, "billo.loyalty", "reserve", [customer.id, 8000, `parallel-${stamp}-${i}`, deskId, 100000])
    .then((r) => ({ ok: true, r }), (e) => ({ ok: false, e: e.message }));
const results = await Promise.all([attempt(a, deskA, 1), attempt(b, deskB, 2)]);
card = await call(head, "billo.loyalty", "get_customer", [phone]);
const passed = results.filter((r) => r.ok).length;
const ok = passed === 1 && card.balance === 10000 && card.hold === 8000;
console.log(`${ok ? "[PASS]" : "[FAIL]"} two parallel 8 000 spends from 10 000: ${passed} passed, balance=${card.balance}, reserved=${card.hold}`
    + ` | refused: ${results.filter((r) => !r.ok).map((r) => r.e).join("; ")}`);
// clean up: give the reservation back
await call(a, "billo.loyalty", "release", [customer.id, `parallel-${stamp}-1`, deskA]).catch(() => {});
await call(b, "billo.loyalty", "release", [customer.id, `parallel-${stamp}-2`, deskB]).catch(() => {});
process.exit(ok ? 0 : 1);
