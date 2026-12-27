#!/usr/bin/env node
// Billo UI smoke test (T02, T16 + B02 acceptance): checks the Billo login page,
// logs in with the test users from .env.test-users, opens every Billo page at 1366x768, 1440x900 and 390 px,
// collects browser console errors / exceptions and saves screenshots.
//
//   node scripts/ui_smoke.mjs [--url http://127.0.0.1:8071] [--out /tmp/billo-ui]
//
// Requires Google Chrome. Uses the Chrome DevTools Protocol over Node's
// built-in WebSocket (Node >= 22); no npm packages. TEST SERVERS ONLY.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = Object.fromEntries(
    process.argv.slice(2).reduce((acc, a, i, all) => (a.startsWith("--") ? [...acc, [a.slice(2), all[i + 1]]] : acc), [])
);
const BASE = args.url || "http://127.0.0.1:8071";
const OUT = args.out || join(tmpdir(), "billo-ui");
const CHROME = args.chrome || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const PORT = 9333;
mkdirSync(OUT, { recursive: true });

const env = Object.fromEntries(
    readFileSync(join(ROOT, ".env.test-users"), "utf8")
        .split("\n")
        .filter((l) => l.includes("=") && !l.startsWith("#"))
        .map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)])
);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const failures = [];
const check = (label, ok, detail = "") => {
    console.log(`[${ok ? "PASS" : "FAIL"}] ${label}${detail ? " — " + detail : ""}`);
    if (!ok) failures.push(label);
};

// ------------------------------------------------------------------ CDP
class Page {
    constructor(ws) {
        this.ws = ws;
        this.id = 0;
        this.pending = new Map();
        this.errors = [];
        ws.addEventListener("message", (ev) => {
            const msg = JSON.parse(ev.data);
            if (msg.id && this.pending.has(msg.id)) {
                const { resolve, reject } = this.pending.get(msg.id);
                this.pending.delete(msg.id);
                msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result);
            } else if (msg.method === "Runtime.exceptionThrown") {
                this.errors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
            } else if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
                this.errors.push(msg.params.args.map((a) => a.value ?? a.description).join(" "));
            } else if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error") {
                // Ignore favicon/network noise unrelated to Billo assets.
                if (!/favicon|\/web\/image/.test(msg.params.entry.url || "")) {
                    this.errors.push(`${msg.params.entry.text} ${msg.params.entry.url || ""}`);
                }
            }
        });
    }
    send(method, params = {}) {
        const id = ++this.id;
        this.ws.send(JSON.stringify({ id, method, params }));
        return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
    }
    async eval(expression) {
        const r = await this.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
        if (r.exceptionDetails) {
            throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
        }
        return r.result.value;
    }
    async waitFor(expression, timeout = 20000) {
        const start = Date.now();
        while (Date.now() - start < timeout) {
            try {
                if (await this.eval(expression)) return true;
            } catch {
                /* page navigating */
            }
            await sleep(200);
        }
        return false;
    }
    async goto(url) {
        await this.send("Page.navigate", { url });
        await sleep(300);
        await this.waitFor("document.readyState === 'complete'");
    }
    async viewport(width, height, mobile = false) {
        await this.send("Emulation.setDeviceMetricsOverride", {
            width, height, deviceScaleFactor: 1, mobile,
        });
    }
    async screenshot(name) {
        const { data } = await this.send("Page.captureScreenshot", { format: "png" });
        const path = join(OUT, `${name}.png`);
        writeFileSync(path, Buffer.from(data, "base64"));
        return path;
    }
}

async function openBrowser() {
    // one reused profile: a new folder per run filled the disk (≈190 MB each)
    const profile = join(tmpdir(), "billo-chrome-profile");
    mkdirSync(profile, { recursive: true });
    const chrome = spawn(CHROME, [
        "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
        "--no-first-run", "--no-default-browser-check", "--disable-extensions", "about:blank",
    ], { stdio: "ignore" });
    for (let i = 0; i < 50; i++) {
        try {
            const targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
            const page = targets.find((t) => t.type === "page");
            if (page) {
                const ws = new WebSocket(page.webSocketDebuggerUrl);
                await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
                const p = new Page(ws);
                await p.send("Runtime.enable");
                await p.send("Log.enable");
                await p.send("Page.enable");
                return { chrome, page: p };
            }
        } catch {
            /* not ready */
        }
        await sleep(200);
    }
    chrome.kill();
    throw new Error("Chrome did not start");
}

async function login(page, prefix) {
    return loginWith(page, env[prefix + "_LOGIN"], env[prefix + "_PASSWORD"]);
}

async function loginWith(page, userLogin, password) {
    // Let a navigation still in flight (lock → logout → PIN page) finish:
    // its late Set-Cookie would otherwise break the CSRF token of the form.
    await page.waitFor("document.readyState === 'complete'", 5000).catch(() => {});
    await sleep(800);
    await page.send("Network.clearBrowserCookies").catch(() => {});
    await page.goto(`${BASE}/web/login?db=${env.TEST_DB}`);
    await page.eval(`(() => {
        document.querySelector('input[name=login]').value = ${JSON.stringify(userLogin)};
        document.querySelector('input[name=password]').value = ${JSON.stringify(password)};
        document.querySelector('form.oe_login_form, form[action*=login]').submit();
        return true;
    })()`);
    await sleep(500);
    return page.waitFor("!location.pathname.startsWith('/web/login')", 15000);
}

/**
 * A second session without a browser: what "somebody else" does meanwhile
 * (used to check that open screens follow changes live).
 */
async function rpcSession(prefix) {
    const res = await fetch(`${BASE}/web/session/authenticate`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ jsonrpc: "2.0", params: { db: env.TEST_DB, login: env[prefix + "_LOGIN"], password: env[prefix + "_PASSWORD"] } }),
    });
    const cookie = (res.headers.getSetCookie?.() || []).map((c) => c.split(";")[0]).join("; ");
    const body = await res.json();
    if (!body.result?.uid) {
        throw new Error("rpc sign-in failed");
    }
    return async (model, method, args = [], kwargs = {}) => {
        const r = await fetch(`${BASE}/web/dataset/call_kw/${model}/${method}`, {
            method: "POST", headers: { "Content-Type": "application/json", Cookie: cookie },
            body: JSON.stringify({ jsonrpc: "2.0", method: "call", params: { model, method, args, kwargs } }),
        });
        const json = await r.json();
        if (json.error) {
            throw new Error(json.error.data?.message || json.error.message);
        }
        return json.result;
    };
}

/** PIN employees (branch manager, storekeeper, cashier): device cookie + keypad. */
async function loginPin(page, prefix) {
    await page.send("Network.clearBrowserCookies").catch(() => {});
    const host = new URL(BASE).hostname;
    await page.send("Network.setCookie", { name: "billo_device", value: env[prefix + "_DEVICE"], domain: host, path: "/", httpOnly: true });
    await page.goto(`${BASE}/web/login/pin?db=${env.TEST_DB}`);
    if (!(await page.waitFor("!!document.querySelector('.billo-pin__keypad')", 10000))) {
        return false;
    }
    for (const digit of env[prefix + "_PIN"]) {
        await page.eval(`document.querySelector('.billo-pin__key[data-digit="${digit}"]').click()`);
    }
    await page.eval("document.querySelector('.billo-pin__key--submit').click()");
    return page.waitFor("!location.pathname.startsWith('/web/login')", 15000);
}

/** Password sign-in attempt that must be refused (stays on the login page). */
async function passwordRefused(page, prefix) {
    await loginWith(page, env[prefix + "_LOGIN"], env[prefix + "_PASSWORD"]);
    await sleep(800);
    return page.eval("location.pathname.startsWith('/web/login') && !!document.querySelector('.alert-danger, .billo-auth__error, p.alert')");
}

async function openPage(page, path, label) {
    page.errors = [];
    await page.goto(`${BASE}/odoo/${path}`);
    const ready = await page.waitFor(
        "!!document.querySelector('.billo-app') && !document.querySelector('.billo-main .billo-state--loading')", 25000);
    await sleep(400);
    const title = await page.eval("document.querySelector('.billo-page-header__title')?.textContent || ''");
    const state = await page.eval("document.querySelector('.billo-main .billo-state')?.className || ''");
    check(`${label}: ${path} renders`, ready && !/billo-state--(error|forbidden|offline)/.test(state),
        `${title}${state ? " [" + state + "]" : ""}`);
    check(`${label}: ${path} has no console errors`, page.errors.length === 0, page.errors.slice(0, 3).join(" | "));
    return { title, state };
}

const VIEWPORTS = [
    { name: "cashdesk-1366", width: 1366, height: 768 },
    { name: "laptop-1440", width: 1440, height: 900 },
    { name: "phone-390", width: 390, height: 844, mobile: true },
];

const { chrome, page } = await openBrowser();
// The browser profile is reused between runs, and the cash desk keeps its open
// orders in IndexedDB: a run that was cut short must not leave a cart to the next one.
await page.send("Storage.clearDataForOrigin", { origin: BASE, storageTypes: "indexeddb" }).catch(() => {});
try {
    await page.send("Network.enable");

    // ------------------------------------------------ Billo login page (01B)
    for (const vp of VIEWPORTS) {
        await page.viewport(vp.width, vp.height, vp.mobile);
        await page.send("Network.clearBrowserCookies").catch(() => {});
        page.errors = [];
        await page.goto(`${BASE}/web/login?db=${env.TEST_DB}`);
        const formVisible = await page.waitFor("document.querySelector('form.oe_login_form')?.offsetParent !== null && !!document.querySelector('.billo-auth__card input[name=login]')", 15000);
        check(`login@${vp.name}: Billo sign-in form is visible`, formVisible);
        const traces = await page.eval(`(() => { const h = document.documentElement.outerHTML;
            return ['Powered by', 'odoo.com', '/web/database/manager', '/web/signup', 'company_logo'].filter(t => h.includes(t)); })()`);
        check(`login@${vp.name}: no Odoo branding`, traces.length === 0, traces.join(", "));
        check(`login@${vp.name}: title is Billo`, (await page.eval("document.title")) === "Billo");
        const overflow = await page.eval("document.documentElement.scrollWidth - window.innerWidth");
        check(`login@${vp.name}: no horizontal overflow`, overflow <= 1, `${overflow}px`);
        check(`login@${vp.name}: no console errors`, page.errors.length === 0, page.errors.slice(0, 3).join(" | "));
        await page.screenshot(`login-${vp.name}`);
    }
    await page.viewport(1440, 900);
    await page.eval("[...document.querySelectorAll('.billo-auth__lang')].find(a => a.lang === 'ru').click()");
    await sleep(800);
    await page.waitFor("document.readyState === 'complete'");
    check("login: Russian switch translates the page",
        (await page.eval("document.querySelector('.billo-auth__title')?.textContent.trim()")) === "Вход в систему");
    await page.screenshot("login-ru");
    await page.eval("[...document.querySelectorAll('.billo-auth__lang')].find(a => a.lang === 'uz').click()");
    await sleep(800);
    await page.waitFor("document.readyState === 'complete'");
    check("login: Uzbek switch", (await page.eval("document.querySelector('.billo-auth__title')?.textContent.trim()")) === "Tizimga kirish");

    // ---------------------------------------------- network head, all pages
    check("network head logs in", await login(page, "BILLO_HEAD"));
    await page.waitFor("location.pathname === '/odoo/billo'", 10000);
    check("after sign-in a Billo user lands in Billo, not the Odoo home",
        await page.eval("location.pathname") === "/odoo/billo", await page.eval("location.pathname"));
    for (const vp of VIEWPORTS) {
        await page.viewport(vp.width, vp.height, vp.mobile);
        for (const path of ["billo", "billo-dashboard", "billo-products", "billo-stock", "billo-customers", "billo-staff", "billo-cash-desks"]) {
            await openPage(page, path, `head@${vp.name}`);
            const overflow = await page.eval("document.documentElement.scrollWidth - window.innerWidth");
            check(`head@${vp.name}: ${path} no horizontal page overflow`, overflow <= 1, `${overflow}px`);
            const clipped = await page.eval(`[...document.querySelectorAll('.billo-header button')]
                .filter(b => b.offsetParent && b.getBoundingClientRect().right > window.innerWidth + 1)
                .map(b => b.getAttribute('aria-label') || b.textContent.trim())`);
            check(`head@${vp.name}: ${path} header controls fit the screen`, clipped.length === 0, clipped.join(", "));
            await page.screenshot(`head-${vp.name}-${path}`);
        }
    }

    // ------------------------------------------------ customers (B06)
    await page.viewport(1440, 900);
    await openPage(page, "billo-customers", "head@customers");
    check("customers: 4 KPI cards", (await page.eval("document.querySelectorAll('.billo-customers .billo-kpi').length")) === 4);
    const custStamp = Date.now().toString().slice(-7);
    const custPhone = `95 ${custStamp.slice(0, 3)} ${custStamp.slice(3, 5)} ${custStamp.slice(5, 7)}`;
    await page.eval("document.querySelector('.billo-page-header__actions .btn-primary').click()");
    await page.waitFor("!!document.querySelector('#billo_customer_phone')", 5000);
    await page.eval(`(() => { for (const [sel, v] of [['#billo_customer_phone', ${JSON.stringify(custPhone)}], ['#billo_customer_name', 'Smoke Mijoz ${custStamp}']]) {
        const el = document.querySelector(sel); el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); } })()`);
    await page.eval("document.querySelector('.billo-customer-edit .modal-footer .btn-primary').click()");
    const custCard = await page.waitFor("!!document.querySelector('.billo-customer-dialog .billo-facts')", 10000);
    check("customers: new customer saved and its card opens", custCard,
        await page.eval("document.querySelector('.billo-customer-edit .alert')?.innerText || ''"));
    check("customers: phone stored as +998 format", await page.eval(`(document.querySelector('.billo-customer-dialog .billo-dialog__head .text-muted')?.textContent || '').trim() === '+998 ${custPhone}'`));
    await page.screenshot("head-customer-card");
    await page.eval("document.querySelector('.billo-customer-dialog .modal-footer .btn-primary').click()");
    await sleep(300);
    await page.eval(`(() => { const el = document.querySelector('.billo-customers__search input'); el.value = '+998${custPhone.replace(/ /g, "")}'; el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
    const listed = await page.waitFor(`document.querySelectorAll('.billo-customers tbody tr').length === 1 && document.querySelector('.billo-customers tbody tr').innerText.includes('Smoke M.')`, 10000);
    check("customers: found by phone typed in another format, phone masked", listed
        && await page.eval("document.querySelector('.billo-customers tbody tr td:nth-child(2)').textContent.includes('•••')"));
    await page.screenshot("head-customers");
    check("customers: no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));

    // ------------------------------------------- single-page navigation (SPA)
    await page.viewport(1440, 900);
    await openPage(page, "billo-products", "head@spa");
    await page.eval("(window.__billoNoReload = true, document.querySelector('.billo-sidebar').dataset.spa = '1', true)");
    const clickSection = (name) => page.eval(`[...document.querySelectorAll('.billo-sidebar__link')].find(a => a.textContent.includes(${JSON.stringify(name)})).click()`);
    const stockName = await page.eval("[...document.querySelectorAll('.billo-sidebar__link')].map(a => a.textContent.trim()).find(t => /Ombor|Склад|Warehouse/.test(t))");
    await clickSection(stockName);
    const switched = await page.waitFor(`document.querySelector('.billo-page-header__title')?.textContent.trim() === ${JSON.stringify(stockName)}`, 10000);
    await sleep(600);
    check("SPA: sidebar click opens the section", switched);
    check("SPA: no page reload", await page.eval("window.__billoNoReload === true"));
    check("SPA: shell is kept (sidebar not re-created)", await page.eval("document.querySelector('.billo-sidebar').dataset.spa === '1'"));
    check("SPA: URL follows the section", (await page.eval("location.pathname")) === "/odoo/billo-stock", await page.eval("location.pathname"));
    check("SPA: tab title is the section name", (await page.eval("document.title")) === stockName, await page.eval("document.title"));
    await page.eval("history.back()");
    const back = await page.waitFor("location.pathname === '/odoo/billo-products' && /Mahsulot/.test(document.querySelector('.billo-page-header__title')?.textContent || '')", 10000);
    check("SPA: browser back returns to the previous section without reload", back && await page.eval("window.__billoNoReload === true"));
    // Company scope change without reload
    const companies = await page.eval("document.querySelector('.billo-company').click(), new Promise(r => setTimeout(() => r([...document.querySelectorAll('.billo-dropdown--company .billo-dropdown__item')].map(i => i.textContent.trim())), 400))");
    const current = await page.eval("document.querySelector('.billo-company__name').textContent.trim()");
    const other = companies.find((c) => !c.startsWith(current) && !/Barcha|Все|All/.test(c));
    if (other) {
        await page.eval(`[...document.querySelectorAll('.billo-dropdown--company .billo-dropdown__item')].find(i => i.textContent.trim() === ${JSON.stringify(other)}).click()`);
        const changed = await page.waitFor(`document.querySelector('.billo-company__name')?.textContent.trim() !== ${JSON.stringify(current)} && !!document.querySelector('.billo-page-header__title')`, 15000);
        await sleep(800);
        check("SPA: branch switch without reload", changed && await page.eval("window.__billoNoReload === true"),
            await page.eval("document.querySelector('.billo-company__name')?.textContent.trim()"));
        check("SPA: branch switch has no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));
        // restore the previous scope
        await page.eval("document.querySelector('.billo-company').click()");
        await sleep(400);
        await page.eval(`[...document.querySelectorAll('.billo-dropdown--company .billo-dropdown__item')].find(i => i.textContent.trim().startsWith(${JSON.stringify(current)})).click()`);
        await page.waitFor(`document.querySelector('.billo-company__name')?.textContent.trim() === ${JSON.stringify(current)}`, 15000);
        await sleep(500);
    }
    await page.eval("document.body.click()");

    // ------------------------------------- dashboard drill-down stays in Billo
    await openPage(page, "billo-dashboard", "head@drilldown");
    await page.eval("window.__billoNoReload = true");
    await page.eval("document.querySelector('.billo-kpi').click()");
    const dlg = await page.waitFor("!!document.querySelector('.billo-orders-dialog') && !document.querySelector('.billo-orders-dialog .billo-state--loading')", 10000);
    await sleep(300);
    check("dashboard KPI opens a Billo dialog (not an Odoo list)", dlg
        && (await page.eval("location.pathname")) === "/odoo/billo-dashboard"
        && await page.eval("!document.querySelector('.o_list_view') && getComputedStyle(document.querySelector('.o_navbar')).display === 'none'")
        && await page.eval("window.__billoNoReload === true"), await page.eval("location.pathname"));
    check("dashboard dialog has no error state", await page.eval("!document.querySelector('.billo-orders-dialog .billo-state--error, .billo-orders-dialog .billo-state--forbidden')"));
    await page.screenshot("head-dashboard-drilldown");
    await page.eval("document.querySelector('.billo-orders-dialog .modal-footer .btn-primary').click()");
    await sleep(300);
    check("dashboard dialog closes", await page.eval("!document.querySelector('.billo-orders-dialog')"));

    // ------------------------------------------- design shell (white-label)
    await page.viewport(1440, 900);
    await openPage(page, "billo-products", "head@shell");
    check("Odoo top bar is hidden inside Billo",
        await page.eval("!document.querySelector('.o_navbar') || document.querySelector('.o_navbar').offsetParent === null"));
    check("Inter font is loaded", await page.eval(`document.fonts.ready.then(() => document.fonts.check('600 14px "Billo Inter"'))`));
    check("sidebar is visible on desktop", await page.eval("document.querySelector('.billo-sidebar').getBoundingClientRect().width === 248"));
    const groups = await page.eval("[...document.querySelectorAll('.billo-sidebar__group-title')].map(h => h.textContent.trim())");
    check("sidebar has menu groups", groups.length >= 1, groups.join(", "));
    check("active menu item matches the breadcrumb",
        await page.eval("document.querySelector('.billo-sidebar__link--active')?.textContent.trim() === document.querySelector('.billo-breadcrumb__current')?.textContent.trim()"));
    check("sprite icons render", await page.eval(`[...document.querySelectorAll('.billo-sidebar svg.billo-icon')]
        .every(svg => svg.querySelector('use') && svg.getBoundingClientRect().width > 0)`));
    check("primary button uses the design green", await page.eval(
        "getComputedStyle(document.querySelector('.billo-page-header__actions .btn-primary')).backgroundColor === 'rgb(8, 127, 91)'"));
    await page.send("Input.dispatchKeyEvent", { type: "keyDown", key: "k", code: "KeyK", modifiers: 4, windowsVirtualKeyCode: 75 });
    await page.send("Input.dispatchKeyEvent", { type: "keyUp", key: "k", code: "KeyK", modifiers: 4, windowsVirtualKeyCode: 75 });
    await sleep(200);
    check("Cmd+K focuses the section search", await page.eval("!!document.activeElement?.classList.contains('billo-quicksearch__input')"));
    const query = await page.eval("document.querySelector('.billo-sidebar__link:not(.billo-sidebar__link--active) span')?.textContent.slice(0, 3) || ''");
    await page.send("Input.insertText", { text: query });
    await sleep(200);
    check("section search lists matching sections", await page.eval("document.querySelectorAll('.billo-quicksearch__item').length >= 1"), query);
    await page.screenshot("head-quicksearch");
    await page.eval("document.activeElement.blur()");

    // --------------------------------------- phone: drawer and profile menu
    await page.viewport(390, 844, true);
    await openPage(page, "billo", "head@phone");
    check("phone: sidebar is hidden until opened",
        await page.eval("document.querySelector('.billo-sidebar').getBoundingClientRect().right <= 0"));
    await page.eval("document.querySelector('.billo-header__menu-toggle').click()");
    await sleep(400);
    check("phone: menu button opens the sidebar",
        await page.eval("document.querySelector('.billo-sidebar').getBoundingClientRect().left >= 0"));
    await page.screenshot("head-phone-390-drawer");
    await page.eval("document.querySelector('.billo-sidebar-backdrop').click()");
    await sleep(300);
    await page.eval("document.querySelector('.billo-header .billo-avatar').click()");
    const langItems = await page.waitFor("document.querySelectorAll('.billo-dropdown .billo-dropdown__lang').length >= 2", 5000);
    check("phone: languages are reachable in the profile menu", langItems);
    await page.screenshot("head-phone-390-profile-menu");
    await page.eval("document.body.click()");

    // ---------------------------------------- language switch (UZ -> RU -> UZ)
    await page.viewport(1440, 900);
    await openPage(page, "billo-products", "head");
    const before = await page.eval("document.querySelector('.billo-page-header__title').textContent");
    // Languages are switched from the profile menu.
    const pickLanguage = async (pattern) => {
        await page.eval("document.querySelector('.billo-header .billo-avatar').click()");
        await page.waitFor("document.querySelectorAll('.billo-dropdown .billo-dropdown__lang').length >= 2", 5000);
        await page.eval(`[...document.querySelectorAll('.billo-dropdown .billo-dropdown__lang')].find(i => ${pattern}.test(i.textContent)).click()`);
        await sleep(1500);
        await page.waitFor("!!document.querySelector('.billo-page-header__title')", 20000);
        return page.eval("document.querySelector('.billo-page-header__title').textContent");
    };
    const ru = await pickLanguage("/Russ|Рус/i");
    check("language switch to RU translates the page", ru === "Товары", `${before} -> ${ru}`);
    await page.screenshot("head-ru-products");
    const uz = await pickLanguage("/Uzbek|O.zbek|Ўзбек/i");
    check("language switch back to UZ", uz === "Mahsulotlar", uz);

    // --------------------------------- quick product form + receipt (manager)
    check("sign-in rule: branch manager cannot use a password", await passwordRefused(page, "BILLO_MANAGER"));
    check("branch manager logs in with the PIN", await loginPin(page, "BILLO_MANAGER"));
    await openPage(page, "billo-products", "manager");
    const barcode = "00" + Date.now().toString().slice(-11);
    await page.eval(`[...document.querySelectorAll('.billo-page-header__actions button')].at(-1).click()`);
    const dialog = await page.waitFor("!!document.querySelector('.billo-dialog input[name=name]')");
    check("quick form opens", dialog);
    await page.eval(`(() => {
        const set = (name, value) => {
            const el = document.querySelector('.billo-dialog [name=' + name + ']');
            el.value = value;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
        };
        set('name', 'UI smoke taglik ${barcode}');
        set('barcode', '${barcode}');
        set('list_price', '99000');
        set('receipt_qty', '12');
        return true;
    })()`);
    await sleep(300);
    await page.screenshot("manager-quick-form");
    // double click on purpose: must not create two products / receipts
    await page.eval("(() => { const b = document.querySelector('.billo-dialog .modal-footer .btn-primary'); b.click(); b.click(); return true; })()");
    const saved = await page.waitFor("document.querySelectorAll('.billo-dialog .billo-step--done').length === 2", 20000);
    check("quick form: product saved and received (2 steps done)", saved,
        await page.eval("document.querySelector('.billo-dialog .billo-steps')?.innerText || document.querySelector('.billo-dialog .alert')?.innerText || ''"));
    await page.screenshot("manager-quick-form-done");
    await page.eval("document.querySelector('.billo-dialog .modal-footer .btn-primary')?.click()");
    await sleep(500);
    await openPage(page, "billo-stock", "manager");
    await page.eval(`(() => { const i = document.querySelector('.billo-search__input'); i.value = '${barcode}';
        i.dispatchEvent(new Event('input', { bubbles: true }));
        i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); return true; })()`);
    const stockOk = await page.waitFor(`[...document.querySelectorAll('.billo-table tbody tr')].some(tr => tr.innerText.includes('${barcode}') && tr.innerText.includes('12'))`, 15000);
    check("stock page shows the 12 received units after reload", stockOk);
    await page.screenshot("manager-stock-after-receipt");

    // ------------------------- no exit to Odoo: document, import, profile
    check("stock page: 5 tabs (stock, lots, transfers, documents, counts)",
        await page.eval("document.querySelectorAll('.billo-tabs__tab').length === 5"));
    await page.eval("document.querySelectorAll('.billo-tabs__tab')[3].click()");
    // wait for the documents (not the stock rows still on screen)
    await page.waitFor("[...document.querySelectorAll('.billo-table tbody tr')].some(tr => /\\/(IN|OUT|INT)\\//.test(tr.innerText))", 15000);
    await page.eval("[...document.querySelectorAll('.billo-table tbody tr')].find(tr => /\\/(IN|OUT|INT)\\//.test(tr.innerText)).click()");
    const docOpen = await page.waitFor("!!document.querySelector('.billo-document-view .billo-table tbody tr')", 10000);
    check("stock document opens in a Billo dialog with its lines", docOpen
        && (await page.eval("location.pathname")) === "/odoo/billo-stock"
        && await page.eval("!document.querySelector('.o_form_view')"), await page.eval("location.pathname"));
    await page.screenshot("manager-stock-document");
    await page.eval("document.querySelector('.billo-document-view .modal-footer .btn-primary').click()");
    await sleep(300);

    // ------------------------- lots and transfers (B04)
    await page.eval("document.querySelectorAll('.billo-tabs__tab')[1].click()");
    check("stock: the lots tab loads", await page.waitFor(
        "!!document.querySelector('.billo-stock__lot-filter') && !document.querySelector('.billo-state--error')", 10000));
    await page.eval("document.querySelectorAll('.billo-tabs__tab')[2].click()");
    check("stock: the transfers tab loads", await page.waitFor(
        "document.querySelector('.billo-tabs__tab--active')?.innerText.length > 0 && !document.querySelector('.billo-state--error') && !document.querySelector('.billo-state--loading')", 10000));
    await page.eval("document.querySelector('.billo-stock__transfer').click()");
    check("stock: the transfer dialog lists the other branches", await page.waitFor(
        "document.querySelectorAll('select[name=dest_warehouse_id] option').length > 1", 10000));
    await page.eval(`(() => { const s = document.querySelector('select[name=dest_warehouse_id]');
        s.value = s.options[1].value; s.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
    await sleep(300);
    check("stock: the transfer dialog explains the route (same STIR or accountant approval)", await page.eval(
        "!!document.querySelector('.billo-transfer .alert-warning, .billo-transfer p.text-muted')"));
    await page.screenshot("manager-transfer-dialog");
    await page.eval("document.querySelector('.billo-transfer .modal-footer .btn-secondary').click()");
    await sleep(300);

    await openPage(page, "billo-products", "manager@import");
    check("products: no 'open in Odoo' button", await page.eval("!document.querySelector('.fa-external-link')"));
    await page.eval("document.querySelector('.billo-products__import').click()");
    check("import opens a Billo dialog", await page.waitFor("!!document.querySelector('.billo-import-dialog')", 10000)
        && await page.eval("!document.querySelector('.o_import_action')"));
    await page.eval(`(() => {
        const csv = 'Nomi;Shtrix-kod;Narx\\nUI import ${barcode};${barcode};120 000\\nYangi mahsulot;;abc\\n';
        const dt = new DataTransfer();
        dt.items.add(new File([csv], 'mahsulotlar.csv', { type: 'text/csv' }));
        const input = document.querySelector('.billo-import-dialog input[type=file]');
        input.files = dt.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
        return true;
    })()`);
    const previewOk = await page.waitFor("!!document.querySelector('.billo-import__summary')", 15000);
    const counts = await page.eval("[...document.querySelectorAll('.billo-import__summary .billo-badge')].map(b => Number(b.textContent.replace(/\\D+/g, '')))");
    check("import preview: 0 new, 1 update, 1 error (nothing saved yet)", previewOk && JSON.stringify(counts) === "[0,1,1]",
        JSON.stringify(counts) + " " + (await page.eval("document.querySelector('.billo-import-dialog .alert')?.innerText || ''")));
    await page.screenshot("manager-import-preview");
    await page.eval("document.querySelector('.billo-import-dialog .modal-footer .btn-light').click()");
    await sleep(300);

    await page.eval("document.querySelector('.billo-header .billo-avatar').click()");
    await page.waitFor("document.querySelectorAll('.billo-dropdown .billo-dropdown__item').length > 2", 5000);
    await page.eval("[...document.querySelectorAll('.billo-dropdown .billo-dropdown__item')].find(i => i.querySelector('.fa-user-o')).click()");
    const profileOk = await page.waitFor("!!document.querySelector('.billo-profile-dialog input#billo_profile_name')", 10000);
    check("my profile opens a Billo dialog (not Odoo preferences)", profileOk
        && await page.eval("!document.querySelector('.o_form_view') && location.pathname === '/odoo/billo-products'"));
    await page.screenshot("manager-profile");
    check("sign-in rule: PIN employee has a PIN tab and no password tab", await page.eval(
        "(() => { const tabs = [...document.querySelectorAll('.billo-profile-dialog .billo-profile__tab')].map(t => t.textContent.trim()); return tabs.length === 2 && tabs.some(t => t.includes('PIN')); })()"));
    await page.eval("document.querySelector('.billo-profile-dialog .modal-footer .btn-light').click()");
    await sleep(300);

    // ----------------------------------------- product categories in Billo
    await page.eval("document.querySelector('.billo-products__categories')?.click()");
    check("categories dialog opens", await page.waitFor("document.querySelectorAll('.billo-categories-dialog tbody tr').length > 0", 10000));
    const categName = `Smoke kategoriya ${Date.now().toString().slice(-6)}`;
    await page.eval("document.querySelector('.billo-categories-dialog .modal-body .btn-primary').click()");
    await page.waitFor("!!document.querySelector('#billo_categ_name')", 5000);
    await page.eval(`(() => { const el = document.querySelector('#billo_categ_name'); el.value = ${JSON.stringify(categName)};
        el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
    await page.eval("document.querySelector('.billo-category-edit .modal-footer .btn-primary').click()");
    const categAdded = await page.waitFor(`[...document.querySelectorAll('.billo-categories-dialog tbody tr')].some(tr => tr.innerText.includes(${JSON.stringify(categName)}))`, 10000);
    check("category added from Billo", categAdded);
    await page.screenshot("manager-categories");
    await page.eval(`[...document.querySelectorAll('.billo-categories-dialog tbody tr')].find(tr => tr.innerText.includes(${JSON.stringify(categName)})).querySelector('.fa-trash-o').closest('button').click()`);
    await page.waitFor("!!document.querySelector('.modal-footer .btn-primary') && document.querySelectorAll('.modal').length > 1", 5000);
    await page.eval("[...document.querySelectorAll('.modal')].pop().querySelector('.modal-footer .btn-primary').click()");
    const categGone = await page.waitFor(`![...document.querySelectorAll('.billo-categories-dialog tbody tr')].some(tr => tr.innerText.includes(${JSON.stringify(categName)}))`, 10000);
    check("empty category deleted", categGone);
    await page.eval("document.querySelector('.billo-categories-dialog .modal-footer .btn-primary').click()");
    await sleep(300);
    check("categories: no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));

    // ------------------------------------------------ cashier: limited menu
    check("sign-in rule: cashier cannot use a password", await passwordRefused(page, "BILLO_CASHIER"));
    check("cashier logs in with the PIN", await loginPin(page, "BILLO_CASHIER"));
    await openPage(page, "billo", "cashier");
    const items = await page.eval("[...document.querySelectorAll('.billo-sidebar__link')].map(a => a.textContent.trim())");
    check("cashier sidebar has no dashboard / warehouse", items.length === 2, items.join(", "));
    page.errors = [];
    await page.goto(`${BASE}/odoo/billo-dashboard`);
    await page.waitFor("!!document.querySelector('.billo-main .billo-state')", 20000);
    const denied = await page.eval("document.querySelector('.billo-main .billo-state')?.className || ''");
    check("cashier: dashboard URL shows access denied", /forbidden/.test(denied), denied);
    await page.screenshot("cashier-dashboard-denied");

    // ------------------- PIN sign-in: managers use a password, cashiers a PIN
    // The network head sees every branch: the test cashier works in another
    // branch than the test branch manager.
    check("head logs in (for PIN setup)", await login(page, "BILLO_HEAD"));
    await page.viewport(1440, 900);
    await openPage(page, "billo", "head@pin");
    await page.eval("document.querySelector('.billo-company').click()");
    await sleep(400);
    await page.eval("[...document.querySelectorAll('.billo-dropdown--company .billo-dropdown__item')].find(i => /Barcha|Все|All/.test(i.textContent))?.click()");
    await sleep(2500);
    const openProfileItem = async (icon) => {
        await page.eval("document.querySelector('.billo-header .billo-avatar').click()");
        await page.waitFor("document.querySelectorAll('.billo-dropdown .billo-dropdown__item').length > 2", 5000);
        return page.eval(`(() => { const i = [...document.querySelectorAll('.billo-dropdown .billo-dropdown__item')].find(i => i.querySelector('${icon}')); if (i) i.click(); return !!i; })()`);
    };
    // Cash desks (B07 step 1): one desk "Smoke Kassa" in the first branch.
    await openPage(page, "billo-cash-desks", "head@desks");
    const deskName = "Smoke Kassa";
    const hasDesk = await page.eval(`[...document.querySelectorAll('.billo-cash-desks tbody tr')].some(tr => tr.children[0].textContent.trim() === ${JSON.stringify(deskName)})`);
    if (!hasDesk) {
        await page.eval("document.querySelector('.billo-page-header__actions .btn-primary').click()");
        await page.waitFor("!!document.querySelector('#billo_desk_name')", 5000);
        await page.eval(`(() => { const el = document.querySelector('#billo_desk_name'); el.value = ${JSON.stringify(deskName)};
            el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
        await page.eval("document.querySelector('.billo-cash-desk-dialog .modal-footer .btn-primary').click()");
    }
    const deskOk = await page.waitFor(`[...document.querySelectorAll('.billo-cash-desks tbody tr')].some(tr => tr.children[0].textContent.trim() === ${JSON.stringify(deskName)})`, 30000);
    check("cash desk added with cash and card", deskOk && await page.eval(`(() => { const tr = [...document.querySelectorAll('.billo-cash-desks tbody tr')].find(tr => tr.children[0].textContent.trim() === ${JSON.stringify(deskName)}); return tr.children[3].textContent.split(',').length >= 2; })()`),
        await page.eval("document.querySelector('.billo-cash-desk-dialog .alert')?.innerText || ''"));
    check("cash desks: no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));
    await page.screenshot("head-cash-desks");

    // Kitchen screens (fast food): the links dialog, the kitchen screen and the order board.
    if (await page.eval("!!document.querySelector('.billo-cash-desks__kitchen')")) {
        await page.eval("document.querySelector('.billo-cash-desks__kitchen').click()");
        check("kitchen: the dialog gives a kitchen link and a board link", await page.waitFor(
            "document.querySelectorAll('.billo-kitchen-dialog input[data-kind]').length >= 2", 8000));
        const kitchenUrl = await page.eval("document.querySelector('.billo-kitchen-dialog input[data-kind=kitchen]').value");
        const boardUrl = await page.eval("document.querySelector('.billo-kitchen-dialog input[data-kind=board]').value");
        page.errors = [];
        await page.goto(kitchenUrl);
        check("kitchen: the screen opens by its link with three columns", await page.waitFor(
            "document.querySelectorAll('.billo-kds__col').length === 3 && !!document.querySelector('.billo-kds__list').children.length", 10000));
        await page.screenshot("kitchen-screen");
        await page.goto(boardUrl);
        check("kitchen: the order board opens by its link", await page.waitFor(
            "document.querySelectorAll('.billo-board__col').length === 2 && !!document.querySelector('.billo-screen__clock').textContent", 10000));
        await page.screenshot("kitchen-board");
        check("kitchen: the screens have no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));
    } else {
        check("kitchen: a fast-food cash desk exists for the screens check", false, "no fast-food cash desk in the test database");
    }
    // Employees page (design screens 02 / 03): add a cashier with a PIN.
    await openPage(page, "billo-staff", "head@staff");
    check("staff: team list is shown", await page.waitFor("document.querySelectorAll('.billo-staff__table tbody tr').length > 0", 10000));
    await page.screenshot("head-staff-list");
    await page.eval("document.querySelector('.billo-page-header__actions .btn-primary').click()");
    check("staff: new employee form opens in Billo", await page.waitFor("!!document.querySelector('.billo-staff__form')", 5000)
        && await page.eval("location.pathname === '/odoo/billo-staff'"));
    const weak = (p) => /^(\d)\1+$/.test(p) || "0123456789".includes(p) || "9876543210".includes(p);
    let pin = "";
    while (!pin || weak(pin)) {
        pin = String(Math.floor(100000 + Math.random() * 900000));
    }
    const cashierName = `Smoke Kassir ${Date.now().toString().slice(-6)}`;
    const setField = (sel, value) => page.eval(`(() => { const el = document.querySelector(${JSON.stringify(sel)});
        el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
    await setField(".billo-staff__form input[name=name]", cashierName);
    await setField(".billo-staff__form select[name=role]", "cashier");
    await setField(".billo-staff__form input[name=pin]", pin);
    await setField(".billo-staff__form input[name=pin_confirm]", pin);
    const cashierBranch = await page.eval("document.querySelector('.billo-staff__branch--on .fw-semibold')?.textContent.trim() || ''");
    const deskSelected = await page.eval(`(() => { const sel = document.querySelector('.billo-staff__form select[name=pos_config_id]');
        const opt = [...sel.options].find(o => o.textContent.trim() === ${JSON.stringify(deskName)});
        if (!opt) return false; sel.value = opt.value; sel.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
    check("staff: cash desk chosen for the cashier", deskSelected);
    check("staff: a main branch is preselected", !!cashierBranch, cashierBranch);
    await page.screenshot("head-staff-new");
    await page.eval("document.querySelector('.billo-staff__actions .btn-primary').click()");
    const added = await page.waitFor(`[...document.querySelectorAll('.billo-staff__table tbody tr')].some(tr => tr.innerText.includes(${JSON.stringify(cashierName)}))`, 10000);
    check("staff: cashier with a PIN saved and listed", added,
        await page.eval("document.querySelector('.billo-staff .alert-danger')?.innerText || ''"));
    check("staff: no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));
    // Loyalty program (B08): page, rules dialog
    await openPage(page, "billo-loyalty", "head@loyalty");
    check("loyalty page: banner, rate and KPIs", await page.waitFor(
        "!!document.querySelector('.billo-loyalty__banner') && /%/.test(document.querySelector('.billo-loyalty__rate-value')?.textContent || '') && document.querySelectorAll('.billo-loyalty .billo-kpi').length === 4", 8000));
    await page.eval("document.querySelector('.billo-loyalty__rules-btn').click()");
    check("loyalty page: rules dialog for the head", await page.waitFor("!!document.querySelector('.billo-loyalty-rules .billo-loyalty-rules__grid')", 5000));
    await page.screenshot("head-loyalty-rules");
    await page.eval("document.querySelector('.modal-footer .btn-light').click()");
    await page.screenshot("head-loyalty");
    // Receipt design (B07): settings with a live 58/80 mm sample
    await openPage(page, "billo-receipt", "head@receipt");
    check("receipt page: sample with JAMI and the fiscal notice", await page.waitFor(
        "/JAMI/.test(document.querySelector('.billo-receipt-sample')?.innerText || '') && /FISKAL/.test(document.querySelector('.billo-receipt-sample').innerText)", 8000));
    await page.eval("(() => { const s = document.querySelector('#billo_receipt_width'); s.value = '58'; s.dispatchEvent(new Event('change', { bubbles: true })); })()");
    check("receipt page: 58 mm narrows the sample", await page.waitFor("!!document.querySelector('.billo-receipt-sample--58')", 3000));
    await page.eval("(() => { const s = document.querySelector('#billo_receipt_width'); s.value = '80'; s.dispatchEvent(new Event('change', { bubbles: true })); })()");
    await page.screenshot("head-receipt-design");
    // Integrations (B09): cards; DEMO bank terminal on the smoke cash desk
    await openPage(page, "billo-integrations", "head@integrations");
    check("integrations page: 6 cards with the bank terminal", await page.waitFor(
        "document.querySelectorAll('.billo-integrations__card').length >= 6 && !!document.querySelector('.billo-integrations__card[data-key=terminal] .billo-integrations__open')", 8000));
    await page.eval("document.querySelector('.billo-integrations__card[data-key=terminal] .billo-integrations__open').click()");
    check("integrations: terminal dialog lists the cash desks", await page.waitFor("!!document.querySelector('.billo-terminal-dialog__desks tbody tr')", 8000));
    const termRow = `[...document.querySelectorAll('.billo-terminal-dialog__desks tbody tr')].find(tr => tr.children[0].textContent.trim() === ${JSON.stringify(deskName)})`;
    await page.eval(`${termRow}?.querySelector('button').click()`);
    await page.waitFor("!!document.querySelector('.billo-terminal-dialog__form')", 5000);
    await page.screenshot("head-terminal-form");
    await page.eval("document.querySelector('.modal-footer .btn-primary').click()");
    check("integrations: DEMO terminal connected to the smoke cash desk", await page.waitFor(`!!${termRow}?.querySelector('.badge')`, 8000),
        await page.eval("document.querySelector('.billo-terminal-dialog .alert')?.innerText || ''"));
    await page.screenshot("head-terminal-dialog");
    const deskCompany = await page.eval(`${termRow}?.children[1].textContent.trim() || ''`);
    await page.eval("document.querySelector('.modal-footer .btn-light').click()");
    await sleep(400);
    check("integrations: card shows the test terminal", await page.waitFor("/DEMO/.test(document.querySelector('.billo-integrations__card[data-key=terminal]')?.innerText || '')", 8000));
    await page.screenshot("head-integrations");
    // Fiscal (B10): DEMO setting for the branch of the smoke cash desk
    await page.eval("document.querySelector('.billo-integrations__card[data-key=fiscal] .billo-integrations__open').click()");
    check("integrations: fiscal dialog lists the branches", await page.waitFor("!!document.querySelector('.billo-fiscal-dialog__companies tbody tr')", 8000));
    const fisRow = `[...document.querySelectorAll('.billo-fiscal-dialog__companies tbody tr')].find(tr => tr.children[0].textContent.trim() === ${JSON.stringify(deskCompany)})`;
    await page.eval(`${fisRow}?.querySelector('button').click()`);
    await page.waitFor("!!document.querySelector('.billo-fiscal-dialog__form')", 5000);
    await page.eval(`(() => { const el = document.querySelector('.billo-fiscal-dialog__form input'); if (!/^\\d{9}$/.test(el.value)) { el.value = '301234567'; el.dispatchEvent(new Event('input', { bubbles: true })); } })()`);
    await sleep(200);
    await page.screenshot("head-fiscal-form");
    await page.eval("document.querySelector('.modal-footer .btn-primary').click()");
    check("integrations: DEMO fiscal setting saved for the branch", await page.waitFor(`!!${fisRow}?.querySelector('.badge')`, 8000),
        await page.eval("document.querySelector('.billo-fiscal-dialog .alert')?.innerText || ''"));
    await page.screenshot("head-fiscal-dialog");
    await page.eval("document.querySelector('.modal-footer .btn-light').click()");
    check("integrations: fiscal card shows the test setting", await page.waitFor("/DEMO|SINOV|TEST|e’tibor/i.test(document.querySelector('.billo-integrations__card[data-key=fiscal]')?.innerText || '')", 8000));
    // Telegram (B11): bot of the branch; the test database never sends
    await page.eval("document.querySelector('.billo-integrations__card[data-key=telegram] .billo-integrations__open').click()");
    check("integrations: Telegram dialog warns about the test database", await page.waitFor(
        "!!document.querySelector('.billo-telegram-dialog__companies tbody tr') && !!document.querySelector('.billo-telegram-dialog .alert-warning')", 8000));
    const tgRow = `[...document.querySelectorAll('.billo-telegram-dialog__companies tbody tr')].find(tr => tr.children[0].textContent.trim() === ${JSON.stringify(deskCompany)})`;
    await page.eval(`${tgRow}?.querySelector('button').click()`);
    await page.waitFor("!!document.querySelector('.billo-telegram-dialog__form')", 5000);
    const fakeToken = `123456789:${"T".repeat(35)}`;
    await page.eval(`(() => { const [token, chat] = document.querySelectorAll('.billo-telegram-dialog__form input.form-control');
        token.value = ${JSON.stringify(fakeToken)}; token.dispatchEvent(new Event('input', { bubbles: true }));
        chat.value = '-1001234567890'; chat.dispatchEvent(new Event('input', { bubbles: true })); })()`);
    await sleep(200);
    await page.eval("document.querySelector('.modal-footer .btn-primary').click()");
    await sleep(1200);
    check("integrations: Telegram bot saved, token not shown back", await page.eval(`(() => {
        const t = document.querySelector('.billo-telegram-dialog__form input[type=password]');
        return !!t && t.value === '' && t.placeholder.includes('•') && !document.body.innerHTML.includes(${JSON.stringify(fakeToken)}); })()`),
        await page.eval("document.querySelector('.billo-telegram-dialog .alert-danger')?.innerText || ''"));
    await page.eval("[...document.querySelectorAll('.modal-footer .btn-light')].find(b => /test|sinov/i.test(b.textContent))?.click()");
    check("integrations: test message is not sent from the test database", await page.waitFor(
        "/test database|sinov/i.test(document.querySelector('.billo-telegram-dialog .alert-danger')?.innerText || '')", 8000),
        await page.eval("document.querySelector('.billo-telegram-dialog')?.innerText.slice(0, 300) || ''"));
    await page.screenshot("head-telegram-form");
    await page.eval("[...document.querySelectorAll('.modal-footer .btn-light')].pop().click()");
    await sleep(300);
    await page.eval("document.querySelector('.modal-footer .btn-light')?.click()");
    await sleep(300);
    // Click / Payme (B09, billo_pay): providers and their keys from the settings, DEMO
    await page.waitFor("!document.querySelector('.billo-telegram-dialog')", 5000);
    await page.eval("document.querySelector('.billo-integrations__card[data-key=online_pay] .billo-integrations__open').click()");
    check("pay: dialog lists the branches with Click and Payme columns", await page.waitFor(`(() => {
        const head = [...document.querySelectorAll('.billo-pay-dialog__branches thead th')].map(th => th.textContent.trim());
        return head.includes('Click') && head.includes('Payme') && !!document.querySelector('.billo-pay-dialog__branches tbody td[data-provider=click]'); })()`, 8000));
    const payCell = (code) => `[...document.querySelectorAll('.billo-pay-dialog__branches tbody tr')].find(tr => tr.children[0].textContent.trim() === ${JSON.stringify(deskCompany)})?.querySelector('td[data-provider=${code}]')`;
    const paySecret = `smoke-secret-${Math.random().toString(36).slice(2, 12)}`;
    const payFill = (name, value) => page.eval(`(() => { const i = document.querySelector('.billo-pay-dialog__form [name=${name}]');
        i.value = ${JSON.stringify(value)}; i.dispatchEvent(new Event('input', { bubbles: true })); })()`);
    for (const code of ["click", "payme"]) {
        await page.eval(`${payCell(code)}.querySelector('.billo-pay-dialog__edit').click()`);
        await page.waitFor("!!document.querySelector('.billo-pay-dialog__form')", 5000);
        if (code === "click") {
            check("pay: the form is built from the provider; only DEMO can be chosen", await page.eval(`(() => {
                const f = document.querySelector('.billo-pay-dialog__form');
                const names = [...f.querySelectorAll('input.form-control')].map(i => i.name + ':' + i.type).join();
                const env = [...f.querySelectorAll('select[name=environment] option')].map(o => o.value + ':' + o.disabled).join();
                return names === 'merchant_id:text,service_id:text,merchant_user_id:text,secret_key:password' && env === 'demo:false,test:true,live:true'; })()`),
                await page.eval("[...document.querySelectorAll('.billo-pay-dialog__form input.form-control, .billo-pay-dialog__form option')].map(i => (i.name || i.value) + ':' + (i.type || i.disabled)).join()"));
            await payFill("merchant_id", "12345");
            await payFill("service_id", "67890");
            await payFill("merchant_user_id", "111");
            await payFill("secret_key", paySecret);
            await sleep(200);
            await page.screenshot("head-pay-form");
        }
        await page.eval("document.querySelector('.billo-pay-dialog__save').click()");
        check(`pay: ${code} switched on in DEMO for the branch`, await page.waitFor(
            `!document.querySelector('.billo-pay-dialog__form') && /DEMO/.test(${payCell(code)}?.querySelector('.badge')?.textContent || '')`, 8000),
            await page.eval("document.querySelector('.billo-pay-dialog .alert-danger')?.innerText || ''"));
    }
    await page.screenshot("head-pay-dialog");
    await page.eval(`${payCell("click")}.querySelector('.billo-pay-dialog__edit').click()`);
    await page.waitFor("!!document.querySelector('.billo-pay-dialog__form')", 5000);
    check("pay: IDs are kept, the secret key is not shown back", await page.eval(`(() => {
        const f = document.querySelector('.billo-pay-dialog__form');
        const secret = f.querySelector('[name=secret_key]');
        return f.querySelector('[name=merchant_id]').value === '12345' && secret.value === '' && secret.placeholder.includes('•')
            && !document.body.innerHTML.includes(${JSON.stringify(paySecret)}); })()`));
    await page.eval("[...document.querySelectorAll('.modal-footer .btn-light')].pop().click()");
    await sleep(300);
    await page.eval("[...document.querySelectorAll('.modal-footer .btn-light')].pop().click()");
    check("pay: the card shows the DEMO providers", await page.waitFor(
        "/DEMO.*Click, Payme/.test(document.querySelector('.billo-integrations__card[data-key=online_pay]')?.innerText.replace(/\\n/g, ' ') || '')", 8000),
        await page.eval("document.querySelector('.billo-integrations__card[data-key=online_pay]')?.innerText.replace(/\\n+/g, ' | ') || ''"));
    await sleep(300);
    // Accounting (B12): 7 tabs, statements, 1C package without duplicates
    await openPage(page, "billo-accounting", "head@accounting");
    check("accounting: 8 tabs and 4 KPIs", await page.waitFor(
        "document.querySelectorAll('.billo-accounting__tab').length === 8 && document.querySelectorAll('.billo-accounting .billo-kpi').length === 4", 10000));
    await page.eval("document.querySelector('.billo-accounting__policy').click()");
    check("accounting: the policy dialog shows the cost method and the stock figures", await page.waitFor(
        "document.querySelectorAll('.billo-policy-dialog input[name=method]').length === 2 && !!document.querySelector('.billo-policy-dialog__facts')", 8000));
    await page.screenshot("head-accounting-policy");
    await page.eval("document.querySelector('.billo-policy-dialog .modal-footer .btn-light').click()");
    check("accounting: the policy dialog closes", await page.waitFor("!document.querySelector('.billo-policy-dialog')", 5000));
    await page.eval("document.querySelector('[data-tab=cash_bank]').click()");
    check("accounting: cash and bank shows the sales waiting for the bank", await page.waitFor(
        "!!document.querySelector('.billo-accounting__receipts .billo-accounting__receipt-add')", 8000));
    await page.eval("document.querySelector('.billo-accounting__receipt-add').click()");
    check("accounting: the bank receipt dialog lists the days and proposes their total", await page.waitFor(
        "document.querySelectorAll('.billo-receipt-dialog tbody tr').length > 0 && Number(document.querySelector('.billo-receipt-dialog input[name=amount]').value) > 0", 8000));
    await page.screenshot("head-accounting-receipt");
    await page.eval("document.querySelector('.billo-receipt-dialog .modal-footer .btn-light').click()");
    check("accounting: the bank receipt dialog closes", await page.waitFor("!document.querySelector('.billo-receipt-dialog')", 5000));
    // Supplier invoice of a stock receipt (Invoices tab). Nothing is saved here.
    await page.eval("document.querySelector('.billo-accounting__tab[data-tab=invoices]').click()");
    check("accounting: receipts without a supplier invoice are listed", await page.waitFor(
        "!!document.querySelector('.billo-accounting__bills .billo-accounting__bill-add')", 8000));
    await page.eval("document.querySelector('.billo-accounting__bill-add').click()");
    check("accounting: the supplier invoice dialog opens with the receipt lines and VAT", await page.waitFor(
        "document.querySelectorAll('.billo-bill-dialog .billo-bill-dialog__price').length > 0 && document.querySelector('.billo-bill-dialog select[name=tax]').value !== ''", 8000));
    await page.screenshot("accounting-vendor-bill");
    await page.eval("document.querySelector('.billo-bill-dialog .modal-footer .btn-light').click()");
    check("accounting: the supplier invoice dialog closes", await page.waitFor("!document.querySelector('.billo-bill-dialog')", 5000));
    // Expenses: one expense is entered and taken back, so the test database keeps no trace.
    await page.eval("document.querySelector('.billo-accounting__tab[data-tab=expenses]').click()");
    check("accounting: the expenses tab shows the totals and the add button", await page.waitFor(
        "document.querySelectorAll('.billo-accounting .billo-kpi').length === 4 && !!document.querySelector('.billo-accounting__expense-add')", 8000));
    await page.eval("document.querySelector('.billo-accounting__expense-add').click()");
    check("accounting: the expense dialog offers expense types and cash / bank accounts", await page.waitFor(
        "document.querySelectorAll('.billo-expense-dialog select[name=type] option').length > 3 && document.querySelectorAll('.billo-expense-dialog select[name=journal] option').length > 1", 8000));
    const expenseNote = `smoke xarajat ${Math.floor(1000 + Math.random() * 8999)}`;
    // "All branches" view: the branch is chosen first, the lists below depend on it
    await page.eval(`(() => { const el = document.querySelector('.billo-expense-dialog select[name=branch]');
        if (el && !el.value) { el.value = el.options[1].value; el.dispatchEvent(new Event('change', { bubbles: true })); } })()`);
    await sleep(300);
    await page.eval(`(() => { const d = document.querySelector('.billo-expense-dialog');
        const pick = (sel, index) => { const el = d.querySelector(sel); el.value = el.options[index].value; el.dispatchEvent(new Event('change', { bubbles: true })); };
        const type = (sel, value) => { const el = d.querySelector(sel); el.value = value; el.dispatchEvent(new Event('input', { bubbles: true })); };
        pick('select[name=type]', 1); pick('select[name=journal]', d.querySelector('select[name=journal]').options.length - 1);
        type('input[name=amount]', '12000'); type('input[name=note]', ${JSON.stringify(expenseNote)}); })()`);
    await sleep(300);
    await page.eval("document.querySelector('.billo-expense-dialog__save').click()");
    const expenseRow = `[...document.querySelectorAll('tr[data-expense]')].find(r => r.innerText.includes(${JSON.stringify(expenseNote)}))`;
    check("accounting: the expense is saved and listed", await page.waitFor(`!document.querySelector('.billo-expense-dialog') && !!${expenseRow}`, 10000),
        await page.eval("document.querySelector('.billo-expense-dialog .alert')?.innerText || ''"));
    await page.screenshot("accounting-expenses");
    await page.eval(`${expenseRow}.querySelector('.billo-accounting__expense-cancel').click()`);
    await page.waitFor("!!document.querySelector('.modal .modal-footer .btn-primary')", 5000);
    await page.eval("document.querySelector('.modal .modal-footer .btn-primary').click()");
    check("accounting: the expense is taken back", await page.waitFor(`!${expenseRow} && !document.querySelector('.modal')`, 10000));
    await page.eval("document.querySelector('[data-tab=statements]').click()");
    check("accounting: balance sheet matches (assets = liabilities + equity)", await page.waitFor(
        "!!document.querySelector('[data-statement=balance]') && !document.querySelector('[data-statement=balance] .text-danger')", 5000));
    await page.screenshot("head-accounting-statements");
    await page.eval("document.querySelector('[data-tab=onec]').click()");
    await page.waitFor("!!document.querySelector('.billo-onec__prepare')", 8000);
    await page.eval("document.querySelector('.billo-onec__prepare').click()");
    await page.waitFor("!!document.querySelector('.billo-onec .alert-success')", 10000);
    const packagesBefore = await page.eval("document.querySelectorAll('.billo-onec__history tbody tr').length");
    await page.eval("document.querySelector('.billo-onec__prepare').click()");
    await sleep(1500);
    check("accounting: preparing the same 1C package twice gives no duplicate", await page.eval(
        `document.querySelectorAll('.billo-onec__history tbody tr').length === ${packagesBefore}`),
        await page.eval("document.querySelector('.billo-onec .alert')?.innerText || ''"));
    await page.screenshot("head-accounting-1c");
    // "Connect this computer": the profile menu item leads to the cash desks page.
    check("profile menu: register this device opens the cash desks", await openProfileItem(".fa-desktop")
        && await page.waitFor("location.pathname === '/odoo/billo-cash-desks' && !!document.querySelector('.billo-cash-desks tbody tr')", 10000));
    const deskRow = `[...document.querySelectorAll('.billo-cash-desks tbody tr')].find(tr => tr.children[0].textContent.includes(${JSON.stringify(deskName)}))`;
    const connectBtn = await page.eval(`!!${deskRow}?.querySelector('.billo-cash-desks__connect')`);
    if (connectBtn) {
        await page.eval(`${deskRow}.querySelector('.billo-cash-desks__connect').click()`);
        await page.waitFor("!!document.querySelector('.modal .modal-footer .btn-primary')", 5000);
        await page.eval("document.querySelector('.modal .modal-footer .btn-primary').click()");
    }
    const connected = await page.waitFor(`!!${deskRow}?.querySelector('.billo-status--success') && !!document.querySelector('.billo-cash-desks__device:not(.billo-cash-desks__device--off)')`, 10000);
    await page.screenshot("head-cash-desks-connected");
    check("cash desks: this computer connected to the cash desk", connected,
        await page.eval("document.querySelector('.o_notification_content')?.innerText || ''"));
    await page.goto(`${BASE}/web/session/logout`);
    await sleep(500);
    for (const vp of VIEWPORTS) {
        await page.viewport(vp.width, vp.height, !!vp.mobile);
        await page.goto(`${BASE}/web/login/pin`);
        await page.waitFor("!!document.querySelector('.billo-pin')", 10000);
        await sleep(300);
        check(`pin@${vp.name}: keypad and device shown`, await page.eval("!!document.querySelector('.billo-pin__keypad') && /Kassa|Cash/.test(document.querySelector('.billo-pin__device')?.innerText || '')"));
        check(`pin@${vp.name}: no horizontal overflow`, await page.eval("document.documentElement.scrollWidth <= window.innerWidth"));
        await page.screenshot(`pin-${vp.name}`);
    }
    await page.viewport(1366, 768);
    // As after a sign-out: the page carries "redirect=/odoo", and the cashier
    // must still land on the cash desk, not in the back office.
    await page.goto(`${BASE}/web/login/pin?redirect=/odoo`);
    await page.waitFor("!!document.querySelector('.billo-pin__keypad')", 10000);
    for (const digit of pin) {
        await page.eval(`document.querySelector('.billo-pin__key[data-digit="${digit}"]').click()`);
    }
    check("pin: 6 dots filled", (await page.eval("document.querySelectorAll('.billo-pin__dot--filled').length")) === 6);
    await page.screenshot("pin-filled");
    await page.eval("document.querySelector('.billo-pin__key--submit').click()");
    const pinIn = await page.waitFor("location.pathname.startsWith('/pos/ui')", 20000);
    check("cashier signs in with the PIN and lands on his cash desk", pinIn, await page.eval("location.pathname + location.search"));
    await page.waitFor("!!document.querySelector('.pos, .o-main-components-container, .pos-content')", 30000);
    await sleep(3000);
    await page.screenshot("cashier-pos");
    const who = await page.eval("fetch('/web/session/get_session_info', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then(r => r.json()).then(r => r.result.name)");
    check("PIN session belongs to the new cashier", who === cashierName, who);
    await page.screenshot("cashier-after-pin");

    // ---------------------------------------------- Billo ePOS (B07): one sale
    page.errors = [];
    check("epos: Billo cash screen, no Odoo register screen", await page.waitFor("!!document.querySelector('.billo-epos-sale')", 30000)
        && await page.eval("!document.querySelector('.login-overlay .select-logout') && !document.querySelector('.pos-topheader')"));
    // opening the shift (first sign-in of the day)
    if (await page.waitFor("!!document.querySelector('.modal .modal-footer .btn-primary')", 3000)) {
        check("epos: shift opening popup in Billo words", await page.eval("!!document.querySelector('.modal .billo-shift-open')"));
        await page.eval("document.querySelector('.modal .modal-footer .btn-primary').click()");
        await page.waitFor("!document.querySelector('.modal .modal-footer .btn-primary')", 10000);
    }
    // The cashier name also proves that the data cached in this browser by an
    // earlier cashier of the same open shift is not reused.
    check("epos: header shows billo., branch / cash desk, cashier, Lock", await page.waitFor(`(() => {
        const h = document.querySelector('.billo-epos-header'); if (!h) return false;
        return h.querySelector('.billo-epos-header__word').textContent.trim() === 'billo.' && !!h.querySelector('.billo-epos-header__mark')
            && h.innerText.includes(${JSON.stringify(deskName)}) && h.innerText.includes(${JSON.stringify(cashierName)})
            && !!h.querySelector('.billo-epos-header__lock'); })()`, 8000),
        await page.eval(`(() => { const h = document.querySelector('.billo-epos-header'); return h ? JSON.stringify([h.querySelector('.billo-epos-header__logo')?.textContent, h.innerText, !!h.querySelector('.billo-epos-header__lock')]) : 'no header'; })()`));
    check("epos: product cards with price and stock", await page.waitFor("document.querySelectorAll('.billo-epos-product').length > 0", 10000)
        && await page.eval("/so.m/.test(document.querySelector('.billo-epos-product__price').textContent)"));
    await page.screenshot("epos-sale");

    // ---------------- live: the open cash desk follows the back office.
    // Every wait is far shorter than the 45 s fallback poll of the cash desk,
    // so these pass only when the live messages arrive.
    let liveProductId = null;
    let liveHead = null;
    let liveDesk = null;
    let liveName = null;
    try {
        liveHead = await rpcSession("BILLO_HEAD");
        const desk = (await liveHead("billo.pos", "get_cash_desks")).desks.find((d) => d.name === deskName);
        liveDesk = desk;
        const ctx = { context: { allowed_company_ids: [desk.company_id] } };
        liveName = `Live ${Date.now().toString().slice(-7)}`;
        const made = await liveHead("billo.catalog", "quick_create", [{ name: liveName, barcode: `28${Date.now()}`.slice(0, 13), list_price: 12000 }], ctx);
        liveProductId = made.product.id;
        const card = `document.querySelector('.billo-epos-product[data-product-id="${made.product.template_id}"]')`;
        await page.eval(`(() => { const i = document.querySelector('.billo-epos-search__input'); i.value = ${JSON.stringify(liveName)};
            i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);
        check("live: a product added in the back office appears on the open cash desk", await page.waitFor(`!!${card}`, 12000));
        await liveHead("billo.inventory", "create_receipt", [desk.warehouse_id, [{ product_id: liveProductId, qty: 7 }]], ctx);
        check("live: stock on the card follows a receipt", await page.waitFor(`/^7\\s/.test(${card}?.querySelector('.billo-epos-product__stock')?.textContent.trim() || '')`, 12000),
            await page.eval(`${card}?.querySelector('.billo-epos-product__stock')?.textContent.trim()`));
        // The card shows the price with VAT, so compare with what it showed before.
        const priceBefore = await page.eval(`${card}?.querySelector('.billo-epos-product__price')?.textContent.trim()`);
        await liveHead("billo.catalog", "update_product", [liveProductId, { list_price: 13500 }], ctx);
        check("live: a new price reaches the open cash desk",
            await page.waitFor(`(${card}?.querySelector('.billo-epos-product__price')?.textContent.trim() || '') !== ${JSON.stringify(priceBefore)}`, 12000),
            `${priceBefore} → ` + await page.eval(`${card}?.querySelector('.billo-epos-product__price')?.textContent.trim()`));
        await page.screenshot("epos-live");
    } catch (error) {
        check("live: cash desk follows the back office", false, String(error.message || error).slice(0, 200));
    }
    await page.eval(`(() => { const i = document.querySelector('.billo-epos-search__input'); i.value = '';
        i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);
    await sleep(300);
    await page.eval("[...document.querySelectorAll('.billo-epos-product')].find(c => !/^0\\s|^1\\s/.test(c.querySelector('.billo-epos-product__price').textContent))?.click()");
    check("epos: product added to the cart", await page.waitFor("document.querySelectorAll('.billo-epos-line').length === 1", 5000));
    await page.eval("[...document.querySelectorAll('.billo-epos-line .billo-epos-qty')].pop().click()");
    check("epos: + raises the quantity", await page.waitFor("document.querySelector('.billo-epos-line__qty')?.textContent.trim() === '2'", 3000));
    // the quantity is typed in (24 packs are not 24 taps), then set back to 2
    const pressPopup = async (digits) => {
        for (const d of digits) {
            await page.eval(`[...document.querySelectorAll('.modal button')].find(b => b.textContent.trim() === ${JSON.stringify(d)})?.click()`);
        }
        await page.eval("document.querySelector('.modal-footer .btn-primary').click()");
        await sleep(300);
    };
    for (const digits of ["24", "2"]) {
        await page.eval("document.querySelector('.billo-epos-line__qty').click()");
        await page.waitFor("!!document.querySelector('.modal .modal-footer .btn-primary')", 5000);
        await pressPopup([...digits]);
        if (digits === "24") {
            check("epos: the quantity is typed in", await page.waitFor("document.querySelector('.billo-epos-line__qty')?.textContent.trim() === '24' && !document.querySelector('.modal')", 4000),
                await page.eval("document.querySelector('.billo-epos-line__qty')?.textContent"));
        }
    }
    await page.waitFor("document.querySelector('.billo-epos-line__qty')?.textContent.trim() === '2' && !document.querySelector('.modal')", 4000);
    await page.eval("document.querySelector('.billo-epos-header__menu').click()");
    await sleep(400);
    check("epos: the menu offers cash in / out to the cashier", await page.eval(
        "[...document.querySelectorAll('.o-dropdown-item, .dropdown-item')].some(i => /kirim|chiqim|cash in/i.test(i.textContent))"));
    await page.eval("document.querySelector('.billo-epos-header__menu').click()");
    await sleep(300);
    // line discount: a cashier is limited by the cash desk (default 10%)
    await page.eval("document.querySelector('.billo-epos-line__discount').click()");
    await page.waitFor("!!document.querySelector('.modal .modal-footer .btn-primary')", 5000);
    await pressPopup(["5", "0"]);
    check("epos: cashier cannot give more than the limit", await page.eval("!document.querySelector('.billo-epos-line__discount--on')"));
    await page.eval("document.querySelector('.billo-epos-line__discount').click()");
    await page.waitFor("!!document.querySelector('.modal .modal-footer .btn-primary')", 5000);
    await pressPopup(["1", "0"]);
    check("epos: 10% discount on the line", await page.waitFor("(document.querySelector('.billo-epos-line__discount--on')?.textContent || '').includes('10')", 3000));
    // customer by phone (B06): register a new one at the cash desk
    const eposPhone = `+998 97 ${String(Math.floor(1000000 + Math.random() * 8999999)).replace(/(\d{3})(\d{2})(\d{2})/, "$1 $2 $3")}`;
    await page.eval("document.querySelector('.billo-epos-cart__add-customer').click()");
    await page.waitFor("!!document.querySelector('#billo_epos_phone')", 5000);
    await page.eval(`(() => { const el = document.querySelector('#billo_epos_phone'); el.value = ${JSON.stringify(eposPhone)};
        el.dispatchEvent(new Event('input', { bubbles: true })); })()`);
    await sleep(300);
    await page.eval("document.querySelector('.billo-epos-dialog .modal-footer .billo-epos-btn--primary').click()");
    const nameField = await page.waitFor("!!document.querySelector('#billo_epos_name')", 8000);
    check("epos: unknown phone asks for the name", nameField,
        await page.eval("document.querySelector('.billo-epos-dialog')?.innerText.replace(/\\n+/g, ' | ') || 'no dialog'"));
    await page.eval(`(() => { const el = document.querySelector('#billo_epos_name'); if (!el) return false; el.value = 'Smoke Kassa Mijoz';
        el.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);
    await sleep(200);
    await page.eval("document.querySelector('.billo-epos-dialog .modal-footer .billo-epos-btn--primary').click()");
    check("epos: customer registered by phone and set on the sale",
        await page.waitFor("(document.querySelector('.billo-epos-cart__customer-name')?.textContent || '').includes('Smoke')", 10000),
        await page.eval("document.querySelector('.billo-epos-dialog .alert')?.innerText || ''"));
    await page.eval("document.querySelector('.billo-epos-cart__pay').click()");
    check("epos: payment screen with cash / terminal / mixed", await page.waitFor("document.querySelectorAll('.billo-epos-mode').length === 3", 8000));
    check("epos: Billo Bonus block for the customer (B08)", await page.waitFor("/Billo Bonus/.test(document.querySelector('.billo-epos-bonus')?.innerText || '')", 5000));
    await page.screenshot("epos-payment");
    check("epos: Pay button on screen without scrolling (768 px)", await page.eval("document.querySelector('.billo-epos-pay__actions').getBoundingClientRect().bottom <= window.innerHeight"),
        await page.eval("Math.round(document.querySelector('.billo-epos-pay__actions').getBoundingClientRect().bottom) + ' / ' + window.innerHeight"));
    await page.eval("document.querySelectorAll('.billo-epos-mode')[0].click()");
    await sleep(200);
    await page.eval("document.querySelectorAll('.billo-epos-chip')[1]?.click()");
    await sleep(200);
    check("epos: change is shown for cash", await page.eval("/[0-9]/.test(document.querySelector('.billo-epos-pay__change strong')?.textContent || '')"));
    const orderUuid = await page.eval("odoo.__WOWL_DEBUG__.root.env.services.pos.getOrder().uuid");
    // double click on purpose: one sale only
    await page.eval("(() => { const b = document.querySelector('.billo-epos-pay .validation-button'); b.click(); b.click(); })()");
    check("epos: payment done, result screen", await page.waitFor("!!document.querySelector('.billo-epos-done')", 20000));
    await page.screenshot("epos-done");
    check("epos: Billo receipt with total, discount and footer", await page.waitFor(`(() => {
        const r = document.querySelector('.billo-receipt'); if (!r) return false;
        const t = r.innerText; return /JAMI/.test(t) && /UZS/.test(t) && t.includes('10%') && /rahmat/i.test(t)
            && !document.querySelector('.pos-receipt:not(.billo-receipt)'); })()`, 5000),
        await page.eval("document.querySelector('.billo-receipt')?.innerText.replace(/\\n+/g, ' | ').slice(0, 200) || 'no receipt'"));
    check("epos: fiscal block on the receipt (B10)", await page.waitFor(
        "/Fiskal/i.test(document.querySelector('.billo-receipt .billo-receipt__fiscal')?.innerText || '') && !!document.querySelector('.billo-receipt__fiscal .billo-receipt__small')", 15000),
        await page.eval("document.querySelector('.billo-receipt__fiscal')?.innerText.replace(/\\n+/g, ' | ') || ''"));
    await page.screenshot("epos-fiscal-receipt");
    await sleep(1500);
    const orders = await page.eval(`fetch('/web/dataset/call_kw/pos.order/search_read', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: { model: 'pos.order', method: 'search_read',
            args: [[['uuid', '=', ${JSON.stringify(orderUuid)}]], ['state', 'amount_total', 'amount_paid', 'partner_id', 'billo_bonus_earned']], kwargs: {} } }) })
        .then(r => r.json()).then(r => JSON.stringify(r.result))`);
    const parsed = JSON.parse(orders || "[]");
    check("epos: double click made one paid sale with the customer", parsed.length === 1 && parsed[0].state === "paid"
        && parsed[0].amount_paid >= parsed[0].amount_total && !!parsed[0].partner_id, orders);
    check("epos: bonus accrued on the sale (B08)", parsed.length === 1 && parsed[0].billo_bonus_earned > 0, orders);
    await page.eval("document.querySelector('.billo-epos-done__next').click()");
    check("epos: new sale starts with an empty cart", await page.waitFor("!!document.querySelector('.billo-epos-sale') && !document.querySelector('.billo-epos-line')", 10000));
    // Card sale through the DEMO bank terminal (B09)
    await page.eval("[...document.querySelectorAll('.billo-epos-product')].find(c => !/^0\\s|^1\\s/.test(c.querySelector('.billo-epos-product__price').textContent))?.click()");
    await page.waitFor("document.querySelectorAll('.billo-epos-line').length === 1", 5000);
    await page.eval("document.querySelector('.billo-epos-cart__pay').click()");
    await page.waitFor("document.querySelectorAll('.billo-epos-mode').length === 3", 8000);
    await page.eval("document.querySelectorAll('.billo-epos-mode')[1].click()");
    check("epos: terminal mode sends to the terminal (B09)", await page.waitFor(
        "!!document.querySelector('.billo-epos-terminal') && !document.querySelector('.billo-epos-pay__note')", 5000));
    await page.screenshot("epos-terminal");
    const cardUuid = await page.eval("odoo.__WOWL_DEBUG__.root.env.services.pos.getOrder().uuid");
    await page.eval("document.querySelector('.billo-epos-pay .validation-button').click()");
    check("epos: terminal approved, sale done", await page.waitFor("!!document.querySelector('.billo-epos-done')", 20000),
        await page.eval("document.querySelector('.billo-epos-terminal__error, .billo-epos-terminal')?.innerText || ''"));
    await sleep(1500);
    const cardPay = await page.eval(`fetch('/web/dataset/call_kw/pos.order/search_read', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: { model: 'pos.order', method: 'search_read',
            args: [[['uuid', '=', ${JSON.stringify(cardUuid)}]], ['state', 'amount_total', 'amount_paid', 'payment_ids']], kwargs: {} } }) })
        .then(r => r.json()).then(r => JSON.stringify(r.result))`);
    const cardOrder = JSON.parse(cardPay || "[]");
    check("epos: card sale saved as paid (B09)", cardOrder.length === 1 && cardOrder[0].state === "paid", cardPay);
    const cardTx = await page.eval(`fetch('/web/dataset/call_kw/pos.payment/search_read', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: { model: 'pos.payment', method: 'search_read',
            args: [[['pos_order_id.uuid', '=', ${JSON.stringify(cardUuid)}]], ['transaction_id', 'payment_status']], kwargs: {} } }) })
        .then(r => r.json()).then(r => JSON.stringify(r.result))`);
    check("epos: card payment carries the terminal transaction (B09)", /DEMO-/.test(cardTx || ""), cardTx);
    await page.eval("document.querySelector('.billo-epos-done__next').click()");
    await page.waitFor("!!document.querySelector('.billo-epos-sale') && !document.querySelector('.billo-epos-line')", 10000);

    // ---------------- Click / Payme (DEMO): the cashier scans the customer's payment code
    try {
        const firstProduct = "[...document.querySelectorAll('.billo-epos-product')].find(c => !/^0\\s|^1\\s/.test(c.querySelector('.billo-epos-product__price').textContent))?.click()";
        const scan = (code) => page.eval(`(() => { const i = document.querySelector('.billo-epos-pay__code');
            i.value = ${JSON.stringify(code)}; i.dispatchEvent(new Event('input', { bubbles: true }));
            i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); })()`);
        await page.eval(firstProduct);
        await page.waitFor("document.querySelectorAll('.billo-epos-line').length === 1", 5000);
        await page.eval("document.querySelector('.billo-epos-cart__pay').click()");
        check("pay: Click and Payme under the payment modes, marked DEMO", await page.waitFor(`(() => {
            const w = [...document.querySelectorAll('.billo-epos-wallet')];
            return document.querySelectorAll('.billo-epos-mode').length === 3 && w.map(b => b.dataset.provider).join() === 'click,payme'
                && w.every(b => /DEMO/.test(b.textContent)); })()`, 10000),
            await page.eval("[...document.querySelectorAll('.billo-epos-wallet')].map(b => b.textContent.trim()).join(' | ') || 'no provider buttons'"));
        await page.eval("document.querySelector('.billo-epos-wallet[data-provider=click]').click()");
        check("pay: Click asks to scan the customer's code; nothing can be charged without it", await page.waitFor(
            "!!document.querySelector('.billo-epos-pay__code') && document.querySelector('.billo-epos-pay .validation-button').disabled && /Click orqali yechish/.test(document.querySelector('.billo-epos-pay .validation-button').textContent)", 5000),
            await page.eval("document.querySelector('.billo-epos-pay')?.innerText.replace(/\\n+/g, ' | ').slice(0, 300) || ''"));
        await sleep(300);
        check("pay: the Click screen fits 768 px without scrolling", await page.eval(
            "document.querySelector('.billo-epos-pay .validation-button').getBoundingClientRect().bottom <= window.innerHeight"),
            await page.eval("Math.round(document.querySelector('.billo-epos-pay .validation-button').getBoundingClientRect().bottom) + ' / ' + window.innerHeight"));
        await page.screenshot("epos-pay-click");
        const clickUuid = await page.eval("odoo.__WOWL_DEBUG__.root.env.services.pos.getOrder().uuid");
        await scan("880012345678901234");
        check("pay: Click approved, sale done", await page.waitFor("!!document.querySelector('.billo-epos-done')", 20000),
            await page.eval("document.querySelector('.billo-epos-wallet__error, .billo-epos-wallet-state')?.innerText || ''"));
        await sleep(1500);
        const clickOrder = await liveHead("pos.order", "search_read", [[["uuid", "=", clickUuid]], ["state", "amount_total", "payment_ids"]]);
        const clickLines = clickOrder.length ? await liveHead("pos.payment", "search_read", [[["id", "in", clickOrder[0].payment_ids]], ["payment_method_id", "amount", "transaction_id"]]) : [];
        check("pay: the sale is saved as paid with Click and carries the provider transaction", clickOrder.length === 1 && clickOrder[0].state === "paid"
            && clickLines.length === 1 && clickLines[0].payment_method_id[1] === "Click" && /^DEMO-CLICK-/.test(clickLines[0].transaction_id || ""),
            JSON.stringify(clickLines));
        const clickAttempt = await liveHead("billo.pay.payment", "order_state", [liveDesk.id, clickUuid]);
        check("pay: one approved Click attempt for the sale", clickAttempt.length === 1 && clickAttempt[0].state === "approved"
            && clickAttempt[0].provider === "click" && clickAttempt[0].amount === clickOrder[0]?.amount_total, JSON.stringify(clickAttempt));
        check("pay: the receipt names Click", await page.eval("/Click/.test(document.querySelector('.billo-receipt')?.innerText || '')"),
            await page.eval("document.querySelector('.billo-receipt')?.innerText.replace(/\\n+/g, ' | ').slice(-200) || 'no receipt'"));
        await page.eval("document.querySelector('.billo-epos-done__next').click()");
        await page.waitFor("!!document.querySelector('.billo-epos-sale') && !document.querySelector('.billo-epos-line')", 10000);

        // Payme does not answer: the result is unknown until the status is asked
        await liveHead("billo.pay.settings", "save_account", [liveDesk.company_id, "payme", { demo_scenario: "timeout_approve" }]);
        await page.eval(firstProduct);
        await page.waitFor("document.querySelectorAll('.billo-epos-line').length === 1", 5000);
        await page.eval("document.querySelector('.billo-epos-cart__pay').click()");
        await page.waitFor("!!document.querySelector('.billo-epos-wallet[data-provider=payme]')", 10000);
        await page.eval("document.querySelector('.billo-epos-wallet[data-provider=payme]').click()");
        await page.waitFor("!!document.querySelector('.billo-epos-pay__code')", 5000);
        await scan("PAYME-GO-TOKEN-1234567890");
        check("pay: no answer → unknown, with “Check the status” and no new charge", await page.waitFor(
            "!!document.querySelector('.billo-epos-wallet__check') && !document.querySelector('.billo-epos-pay__code') && document.querySelector('.billo-epos-pay .validation-button').disabled", 15000),
            await page.eval("document.querySelector('.billo-epos-pay')?.innerText.replace(/\\n+/g, ' | ').slice(0, 300) || ''"));
        await page.eval("document.querySelectorAll('.billo-epos-mode')[0].click()");
        await sleep(300);
        check("pay: another way to pay cannot be chosen while the result is unknown", await page.eval(
            "document.querySelector('.billo-epos-wallet[data-provider=payme]').classList.contains('billo-epos-wallet--active') && !document.querySelector('.billo-epos-mode--active') && !!document.querySelector('.billo-epos-wallet__error')"),
            await page.eval("document.querySelector('.billo-epos-wallet__error')?.innerText || 'no message'"));
        check("pay: the unknown-result screen fits 768 px too", await page.eval(
            "document.querySelector('.billo-epos-pay .validation-button').getBoundingClientRect().bottom <= window.innerHeight"),
            await page.eval("Math.round(document.querySelector('.billo-epos-pay .validation-button').getBoundingClientRect().bottom) + ' / ' + window.innerHeight"));
        await page.screenshot("epos-pay-unknown");
        await page.eval("document.querySelector('.billo-epos-wallet__check').click()");
        check("pay: status asked → approved, sale done", await page.waitFor("!!document.querySelector('.billo-epos-done')", 20000),
            await page.eval("document.querySelector('.billo-epos-wallet__error, .billo-epos-wallet-state')?.innerText || ''"));
        await sleep(1500); // the sale is sent to the server before the page is left
        await page.eval("document.querySelector('.billo-epos-done__next').click()");
        await page.waitFor("!!document.querySelector('.billo-epos-sale') && !document.querySelector('.billo-epos-line')", 10000);
    } catch (error) {
        check("pay: Click / Payme at the cash desk", false, String(error.message || error).slice(0, 200));
    } finally {
        await liveHead?.("billo.pay.settings", "save_account", [liveDesk.company_id, "payme", { demo_scenario: "approve" }]).catch(() => {});
    }

    // ---------------- fast food: the same cash desk, set to "Fast food, café"
    const deskVals = (mode) => [liveDesk.id, { name: liveDesk.name, company_id: liveDesk.company_id, warehouse_id: liveDesk.warehouse_id, mode }];
    try {
        await liveHead("billo.pos", "save_cash_desk", deskVals("food"));
        await page.goto(`${BASE}/pos/ui?config_id=${liveDesk.id}&from_backend=1`);
        check("food: order type switch, “Here” by default", await page.waitFor(`(() => {
            const b = [...document.querySelectorAll('.billo-epos-ordertype__btn')];
            return b.length === 2 && b[0].classList.contains('billo-epos-ordertype__btn--on'); })()`, 30000),
            await page.eval("document.querySelector('.billo-epos-cart')?.innerText.replace(/\\n+/g, ' | ').slice(0, 160) || 'no cart'"));
        check("food: wording without barcodes (search, order, dish glyph)", await page.eval(`(() => {
            const ph = document.querySelector('.billo-epos-search__input').placeholder;
            const glyph = document.querySelector('.billo-epos-product use')?.getAttribute('href') || '#dish';
            return !/shtrix|barcode/i.test(ph) && /taom/i.test(ph) && /Buyurtma/.test(document.querySelector('.billo-epos-cart__title').textContent)
                && glyph.endsWith('#dish'); })()`),
            await page.eval("document.querySelector('.billo-epos-search__input').placeholder + ' / ' + document.querySelector('.billo-epos-cart__title').textContent"));
        await page.waitFor("document.querySelectorAll('.billo-epos-product').length > 0", 10000);
        await sleep(800);
        await page.screenshot("epos-food");
        await page.eval("document.querySelectorAll('.billo-epos-ordertype__btn')[1].click()");
        await page.eval("[...document.querySelectorAll('.billo-epos-product')].find(c => !/^0\\s|^1\\s/.test(c.querySelector('.billo-epos-product__price').textContent))?.click()");
        await page.waitFor("document.querySelectorAll('.billo-epos-line').length === 1", 5000);
        check("food: “Take away” chosen", await page.eval("document.querySelectorAll('.billo-epos-ordertype__btn')[1].classList.contains('billo-epos-ordertype__btn--on')"));
        // a note for the dish: the kitchen and the receipt show it
        const foodNote = `izoh ${Math.floor(1000 + Math.random() * 8999)}`;
        await page.eval("document.querySelector('.billo-epos-line__note-btn').click()");
        await page.waitFor("!!document.querySelector('#billo_epos_note')", 5000);
        await page.eval(`(() => { const el = document.querySelector('#billo_epos_note'); el.value = ${JSON.stringify(foodNote)};
            el.dispatchEvent(new Event('input', { bubbles: true })); document.querySelector('.billo-epos-note__save').click(); })()`);
        check("food: a note for the dish is shown on the order line", await page.waitFor(
            `(document.querySelector('.billo-epos-line__note')?.textContent || '') === ${JSON.stringify(foodNote)}`, 5000));
        const foodUuid = await page.eval("odoo.__WOWL_DEBUG__.root.env.services.pos.getOrder().uuid");
        await page.eval("document.querySelector('.billo-epos-cart__pay').click()");
        await page.waitFor("document.querySelectorAll('.billo-epos-mode').length === 3", 8000);
        await page.eval("document.querySelectorAll('.billo-epos-mode')[0].click()");
        await sleep(200);
        await page.eval("document.querySelectorAll('.billo-epos-chip')[1]?.click()");
        await sleep(200);
        await page.eval("document.querySelector('.billo-epos-pay .validation-button').click()");
        check("food: order number and type on the result screen", await page.waitFor(`(() => {
            const o = document.querySelector('.billo-epos-done__order'); if (!o) return false;
            return /^\\d{3}$/.test(o.querySelector('.billo-epos-done__order-no').textContent.trim()) && /Olib ketish/.test(o.innerText)
                && /Yangi buyurtma/.test(document.querySelector('.billo-epos-done__next').textContent); })()`, 20000),
            await page.eval("document.querySelector('.billo-epos-done')?.innerText.replace(/\\n+/g, ' | ').slice(0, 200) || 'no result screen'"));
        check("food: order number and type on the receipt", await page.waitFor(`(() => {
            const o = document.querySelector('.billo-receipt .billo-receipt__order'); if (!o) return false;
            return /^\\d{3}$/.test(o.querySelector('.billo-receipt__order-no').textContent.trim()) && /Olib ketish/i.test(o.innerText); })()`, 8000),
            await page.eval("document.querySelector('.billo-receipt')?.innerText.replace(/\\n+/g, ' | ').slice(0, 160) || 'no receipt'"));
        await page.screenshot("epos-food-done");
        await sleep(1500);
        const foodOrder = await liveHead("pos.order", "search_read", [[["uuid", "=", foodUuid]], ["state", "billo_order_type", "tracking_number"]]);
        check("food: the sale is saved with its order type", foodOrder.length === 1 && foodOrder[0].state === "paid"
            && foodOrder[0].billo_order_type === "takeaway", JSON.stringify(foodOrder));
        check("food: the note is on the receipt", await page.eval(
            `(document.querySelector('.billo-receipt__note')?.textContent || '') === ${JSON.stringify(foodNote)}`));
        // the cashier follows the kitchen: "Orders" lists the order, marks it ready and hands it over
        const foodRow = `[...document.querySelectorAll('.billo-kitchen-orders__row')].find(r => r.innerText.includes(${JSON.stringify(foodNote)}))`;
        await page.eval("document.querySelector('.billo-epos-header__kitchen').click()");
        check("food: “Orders” lists the paid order with its note as new", await page.waitFor(
            `/Yangi/.test(${foodRow}?.querySelector('.billo-kitchen-orders__state')?.textContent || '')`, 10000),
            await page.eval("document.querySelector('.billo-kitchen-orders')?.innerText.replace(/\\n+/g, ' | ').slice(0, 200) || 'no dialog'"));
        const readyBefore = await page.eval("Number(document.querySelector('.billo-epos-header__kitchen-badge')?.textContent || 0)");
        await page.eval(`${foodRow}.querySelector('.billo-kitchen-orders__move').click()`);
        check("food: the cashier marks the order ready and the header counts it", await page.waitFor(
            `/Tayyor/.test(${foodRow}?.querySelector('.billo-kitchen-orders__state')?.textContent || '')
                && Number(document.querySelector('.billo-epos-header__kitchen-badge')?.textContent || 0) === ${readyBefore} + 1`, 8000));
        await page.screenshot("epos-food-orders");
        await page.eval(`${foodRow}.querySelector('.billo-kitchen-orders__move').click()`);
        check("food: handed over, the order leaves the list", await page.waitFor(`!${foodRow}`, 8000));
        await page.eval("document.querySelector('.billo-kitchen-orders .modal-footer .billo-epos-btn').click()");
        await page.waitFor("!document.querySelector('.billo-kitchen-orders')", 5000);
        await page.eval("document.querySelector('.billo-epos-done__next').click()");
        await page.waitFor("!!document.querySelector('.billo-epos-sale') && !document.querySelector('.billo-epos-line')", 10000);
    } catch (error) {
        check("food: fast-food cash desk", false, String(error.message || error).slice(0, 200));
    } finally {
        // back to a shop cash desk for the next run
        await liveHead?.("billo.pos", "save_cash_desk", deskVals("retail")).catch(() => {});
    }
    // ---------------- the day: every sale since the cashier opened it (B07)
    try {
        const day = await liveHead("billo.pos", "day_summary", [liveDesk.id]);
        check("day: header shows since when the day is open", await page.eval(
            "/^Kun · (\\d{2}\\.\\d{2} )?\\d{2}:\\d{2}$/.test(document.querySelector('.billo-epos-header__day')?.innerText.trim() || '')"),
            await page.eval("document.querySelector('.billo-epos-header__day')?.innerText || 'no day button'"));
        await page.eval("document.querySelector('.billo-epos-header__day').click()");
        const cardId = cardOrder[0]?.id;
        check("day: list of all sales of the open day, the card sale among them", await page.waitFor(
            `document.querySelectorAll('.billo-day__order').length === ${Math.min(day.orders.length, 500)} && !!document.querySelector('.billo-day__order[data-order="${cardId}"]')`, 10000)
            && day.open && day.totals.sales >= 3,
            await page.eval("document.querySelectorAll('.billo-day__order').length + ' rows | ' + (document.querySelector('.billo-day')?.innerText.replace(/\\n+/g, ' | ').slice(0, 200) || 'no dialog')")
            + ` | server: ${day.totals.sales} sales`);
        check("day: totals in so‘m, by payment type, opening time and cashier", await page.eval(`(() => {
            const d = document.querySelector('.billo-day'); if (!d) return false;
            const cards = [...d.querySelectorAll('.billo-day__card')];
            return /Kun sotuvlari/.test(d.querySelector('.modal-title').textContent) && /Ochilgan: \\d{2}\\.\\d{2}\\.\\d{4} \\d{2}:\\d{2}/.test(d.querySelector('.billo-day__opened').textContent)
                && cards.length >= 3 && cards.every(c => /so.m/.test(c.querySelector('.billo-day__value').textContent))
                && cards[0].innerText.includes('${day.totals.sales} ') && !/[$]|лв|Odoo/.test(d.innerText)
                && ['Click', 'Payme'].every(name => cards.some(c => c.querySelector('.billo-day__label').textContent.trim() === name)); })()`),
            await page.eval("document.querySelector('.billo-day__cards')?.innerText.replace(/\\n+/g, ' | ') || ''"));
        await page.eval(`document.querySelector('.billo-day__order[data-order="${cardId}"]').click()`);
        check("day: a sale opens with its lines and “Receipt and return”", await page.waitFor(
            "document.querySelectorAll('.billo-day__line').length >= 1 && /Chek va qaytarish/.test(document.querySelector('.billo-day__open-order')?.textContent || '')", 5000));
        await page.screenshot("epos-day");
        await page.eval("document.querySelector('.billo-day .modal-footer .btn-secondary').click()");
        check("day: “Back to sales” returns to the cash screen", await page.waitFor("!document.querySelector('.billo-day') && !!document.querySelector('.billo-epos-sale')", 5000));
    } catch (error) {
        check("day: sales of the day", false, String(error.message || error).slice(0, 200));
    }
    check("epos: no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));
    await page.eval("document.querySelector('.billo-epos-header__lock').click()");
    check("epos: Lock returns to the PIN page", await page.waitFor("location.pathname === '/web/login/pin' && !!document.querySelector('.billo-pin__keypad')", 15000),
        await page.eval("location.pathname"));

    // ---------------- the day is closed in the evening; the next one starts with "Open the day"
    try {
        for (const digit of pin) {
            await page.eval(`document.querySelector('.billo-pin__key[data-digit="${digit}"]').click()`);
        }
        await page.eval("document.querySelector('.billo-pin__key--submit').click()");
        await page.waitFor("location.pathname.startsWith('/pos/ui') && !!document.querySelector('.billo-epos-header__day')", 40000);
        await sleep(2500);
        await page.eval("document.querySelector('.billo-epos-header__day').click()");
        await page.waitFor("!!document.querySelector('.billo-day__close')", 10000);
        await page.eval("document.querySelector('.billo-day__close').click()");
        check("day: closing shows the day in numbers", await page.waitFor(
            "/Kun (\\d{2}\\.\\d{2} )?\\d{2}:\\d{2} da ochilgan · \\d+ ta sotuv · .*so.m/.test(document.querySelector('.modal .payment-methods-overview')?.previousElementSibling?.textContent || '') && /Kunni yopish/.test(document.querySelector('.billo-shift-close')?.textContent || '')", 15000),
            await page.eval("document.querySelector('.modal')?.innerText.replace(/\\n+/g, ' | ').slice(0, 260) || 'no popup'"));
        await page.screenshot("epos-day-closing");
        // count the cash as the cash desk expects it
        await page.eval("document.querySelector('.modal .fa-clone')?.closest('button')?.click()");
        await sleep(400);
        await page.eval("document.querySelector('.billo-shift-close').click()");
        // a difference in cash is asked about once more
        if (!(await page.waitFor("!!document.querySelector('.billo-day-closed')", 8000))) {
            await page.screenshot("epos-day-difference");
            await page.eval("[...document.querySelectorAll('.modal')].pop()?.querySelector('.modal-footer .btn-primary')?.click()");
        }
        check("day: “The day is closed” with the totals", await page.waitFor(
            "/Kun yopildi/.test(document.querySelector('.billo-day-closed .modal-title')?.textContent || '') && /Sotuvlar: \\d+ ta, jami .*so.m/.test(document.querySelector('.billo-day-closed .modal-body')?.textContent || '')", 25000),
            await page.eval("[...document.querySelectorAll('.modal')].map(m => m.innerText.replace(/\\n+/g, ' | ').slice(0, 200)).join(' || ') || 'no dialog'"));
        await page.screenshot("epos-day-closed");
        await page.eval("document.querySelector('.billo-day-closed .modal-footer .btn-primary').click()");
        check("day: after closing the cash desk is locked (PIN page, no Odoo)", await page.waitFor("location.pathname === '/web/login/pin' && !!document.querySelector('.billo-pin__keypad')", 15000),
            await page.eval("location.pathname"));
        const closed = await liveHead("billo.pos", "day_summary", [liveDesk.id]);
        check("day: the server has no open day for the cash desk", closed.open === false && !closed.session, JSON.stringify(closed).slice(0, 160));
        for (const digit of pin) {
            await page.eval(`document.querySelector('.billo-pin__key[data-digit="${digit}"]').click()`);
        }
        await page.eval("document.querySelector('.billo-pin__key--submit').click()");
        check("day: next sign-in asks to open the day", await page.waitFor("/Kunni ochish/.test(document.querySelector('.modal .billo-shift-open')?.textContent || '')", 40000),
            await page.eval("document.querySelector('.modal')?.innerText.replace(/\\n+/g, ' | ').slice(0, 160) || location.pathname"));
        await page.screenshot("epos-day-open");
        await page.eval("document.querySelector('.modal .billo-shift-open').click()");
        await page.waitFor("!document.querySelector('.modal .billo-shift-open')", 10000);
        check("day: the header shows the opening time at once", await page.waitFor(
            "/^Kun · \\d{2}:\\d{2}$/.test(document.querySelector('.billo-epos-header__day')?.innerText.trim() || '')", 5000),
            await page.eval("document.querySelector('.billo-epos-header__day')?.innerText || 'no day button'"));
        await page.eval("document.querySelector('.billo-epos-header__day').click()");
        check("day: the new day starts empty", await page.waitFor("/Bugun hali sotuv yo.q/.test(document.querySelector('.billo-day')?.innerText || '') && !document.querySelector('.billo-day__order')", 10000),
            await page.eval("document.querySelector('.billo-day')?.innerText.replace(/\\n+/g, ' | ').slice(0, 200) || 'no dialog'"));
        await page.screenshot("epos-day-new");
        check("day: no console errors", page.errors.length === 0, page.errors.slice(0, 2).join(" | "));
        await page.goto(`${BASE}/web/session/logout`);
    } catch (error) {
        check("day: closing the day", false, String(error.message || error).slice(0, 200));
    }

    // ------------- initial password: manager gives it, employee changes it
    const headBack = await login(page, "BILLO_HEAD");
    check("head logs in (initial password)", headBack,
        await page.eval("location.pathname + ' | ' + (document.querySelector('.alert-danger, .alert')?.innerText || document.body.innerText.slice(0, 120))"));
    await page.viewport(1440, 900);

    // ---------------- live: an open back-office page follows other people's changes
    if (liveHead && liveProductId) {
        await openPage(page, "billo-products", "head@live");
        check("header: Billo logo (mark and wordmark)", await page.eval(`(() => {
            const b = document.querySelector('.billo-header .billo-header__brand'); if (!b) return false;
            const r = b.querySelector('.billo-header__logo').getBoundingClientRect();
            return r.width > 20 && b.querySelector('.billo-header__wordmark').textContent.trim() === 'billo.'; })()`));
        await page.eval(`(() => { const i = document.querySelector('.billo-search__input'); i.value = ${JSON.stringify(liveName)};
            i.dispatchEvent(new Event('input', { bubbles: true }));
            i.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); return true; })()`);
        const liveRow = `[...document.querySelectorAll('.billo-table tbody tr')].find(tr => tr.innerText.includes(${JSON.stringify(liveName)}))`;
        await page.waitFor(`!!${liveRow}`, 15000);
        const rowBefore = await page.eval(`${liveRow}?.innerText.replace(/\\s+/g, ' ')`);
        await liveHead("billo.catalog", "update_product", [liveProductId, { list_price: 14700 }],
            { context: { allowed_company_ids: [liveDesk.company_id] } });
        check("live: products page shows a price changed by somebody else, no reload",
            await page.waitFor(`/14\\s?700/.test(${liveRow}?.innerText || '')`, 12000),
            `${rowBefore} → ` + await page.eval(`${liveRow}?.innerText.replace(/\\s+/g, ' ')`));
        await page.screenshot("head-live-products");
    }
    await openPage(page, "billo-staff", "head@password");
    await page.eval("document.querySelector('.billo-page-header__actions .btn-primary').click()");
    await page.waitFor("!!document.querySelector('.billo-staff__form')", 5000);
    const stamp = Date.now().toString().slice(-6);
    const keeperEmail = `smoke.buxgalter.${stamp}@example.com`;
    const firstPassword = `Bosh-${Math.random().toString(36).slice(2, 10)}`;
    const ownPassword = `Ozim-${Math.random().toString(36).slice(2, 10)}`;
    await setField(".billo-staff__form input[name=name]", `Smoke Buxgalter ${stamp}`);
    await setField(".billo-staff__form select[name=role]", "accountant");
    await sleep(200);
    await setField(".billo-staff__form input[name=email]", keeperEmail);
    check("staff: initial password fields for an accountant", await page.eval("!!document.querySelector('.billo-staff__form input[name=password]') && !document.querySelector('.billo-staff__form input[name=pin]')"));
    await setField(".billo-staff__form input[name=password]", firstPassword);
    await setField(".billo-staff__form input[name=password_confirm]", firstPassword);
    await page.screenshot("head-staff-initial-password");
    await page.eval("document.querySelector('.billo-staff__actions .btn-primary').click()");
    const keeperAdded = await page.waitFor(`[...document.querySelectorAll('.billo-staff__table tbody tr')].some(tr => tr.innerText.includes(${JSON.stringify(keeperEmail)}))`, 10000);
    check("staff: accountant with an initial password saved", keeperAdded,
        await page.eval("document.querySelector('.billo-staff .alert-danger')?.innerText || ''"));
    check("staff: status is waiting for the first sign-in", await page.eval(`[...document.querySelectorAll('.billo-staff__table tbody tr')].find(tr => tr.innerText.includes(${JSON.stringify(keeperEmail)}))?.querySelector('.billo-status--warning') !== null`));
    check("accountant signs in with the initial password", await loginWith(page, keeperEmail, firstPassword));
    const forced = await page.waitFor("!!document.querySelector('.billo-force-password #billo_force_new')", 20000);
    check("first sign-in asks for a new password", forced);
    await page.screenshot("accountant-force-password");
    await page.eval("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))");
    await sleep(600);
    check("the password dialog cannot be skipped", await page.eval("!!document.querySelector('.billo-force-password')"));
    await setField("#billo_force_old", firstPassword);
    await setField("#billo_force_new", ownPassword);
    await setField("#billo_force_confirm", ownPassword);
    await page.eval("document.querySelector('.billo-force-password .modal-footer .btn-primary').click()");
    check("new password saved, dialog closed", await page.waitFor("!document.querySelector('.billo-force-password')", 10000),
        await page.eval("document.querySelector('.billo-force-password .alert')?.innerText || ''"));
    check("accountant signs in with the own password", await loginWith(page, keeperEmail, ownPassword)
        && await page.waitFor("!!document.querySelector('.billo-app')", 20000));
    await sleep(1500);
    check("no password dialog after the change", await page.eval("!document.querySelector('.billo-force-password')"));
} finally {
    chrome.kill();
}
console.log(`\nScreenshots: ${OUT}\n${failures.length} failure(s)`);
failures.forEach((f) => console.log(" -", f));
process.exit(failures.length);
