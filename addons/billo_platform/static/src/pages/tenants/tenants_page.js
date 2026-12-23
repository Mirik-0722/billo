import { useBilloLive } from "@billo_web/core/live";
import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { browser } from "@web/core/browser/browser";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloSearch } from "@billo_web/components/search/billo_search";
import { BilloState } from "@billo_web/components/state/billo_state";

// While something is in the queue the page also asks by itself (the live
// message can be missed when the connection drops).
const BUSY_POLL_MS = 4000;

function jobLabel(kind) {
    return {
        create: _t("Creating"),
        block: _t("Blocking"),
        unblock: _t("Unblocking"),
        archive: _t("Archiving"),
        backup: _t("Backing up"),
        update: _t("Updating"),
        sync: _t("Synchronising"),
    }[kind] || kind;
}
function jobDone(kind) {
    return {
        create: _t("Created"),
        block: _t("Blocked"),
        unblock: _t("Unblocked"),
        archive: _t("Archived"),
        backup: _t("Backed up"),
        update: _t("Updated"),
        sync: _t("Synchronised"),
    }[kind] || kind;
}
/** Billo is sold in so‘m, whatever the currency of the panel database. */
function formatSom(value) {
    const digits = String(Math.round(value || 0)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
    return _t("%s so‘m", digits);
}
function formatDate(value) {
    if (!value) {
        return "";
    }
    const date = value.length > 10 ? luxon.DateTime.fromSQL(value, { zone: "utc" }).toLocal() : luxon.DateTime.fromISO(value);
    return date.isValid ? date.toFormat(value.length > 10 ? "dd.MM.yyyy HH:mm" : "dd.MM.yyyy") : "";
}

/** New firm / edit a firm. */
export class TenantDialog extends Component {
    static template = "billo_platform.TenantDialog";
    static components = { Dialog };
    static props = { tenant: { type: Object, optional: true }, data: Object, onSaved: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        const t = this.props.tenant;
        this.state = useState({
            name: t?.name || "",
            code: t?.code || "",
            codeTouched: Boolean(t),
            admin_email: t?.admin_email || "",
            contact: t?.contact || "",
            phone: t?.phone || "",
            plan: t?.plan || "trial",
            price: t?.price || 0,
            paid_until: t?.paid_until || "",
            note: t?.note || "",
            busy: false,
            error: "",
        });
    }
    get title() {
        return this.props.tenant ? _t("Edit firm") : _t("New firm");
    }
    get isNew() {
        return !this.props.tenant;
    }
    /** The administrator's email can be fixed only before the firm exists. */
    get emailLocked() {
        return Boolean(this.props.tenant) && this.props.tenant.state !== "failed";
    }
    get address() {
        return this.props.data.url_example.replace("firma", this.state.code || "…");
    }
    onName(ev) {
        this.state.name = ev.target.value;
        if (this.isNew && !this.state.codeTouched) {
            // Suggest a subdomain from the name: latin letters and digits only.
            this.state.code = this.state.name.toLowerCase().replace(/[^a-z0-9]/g, "").replace(/^[0-9]+/, "").slice(0, 31);
        }
    }
    onCode(ev) {
        this.state.codeTouched = true;
        this.state.code = ev.target.value.toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 31);
        ev.target.value = this.state.code;
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        const s = this.state;
        const vals = {
            name: s.name, contact: s.contact, phone: s.phone, plan: s.plan,
            price: s.price || 0, paid_until: s.paid_until || false, note: s.note,
        };
        if (!this.emailLocked) {
            vals.admin_email = s.admin_email;
        }
        try {
            const saved = this.isNew
                ? await this.orm.call("billo.platform", "create_tenant", [{ ...vals, code: s.code }])
                : await this.orm.call("billo.platform", "save_tenant", [this.props.tenant.id, vals]);
            await this.props.onSaved(saved);
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}

/** Why the firm is blocked. */
export class TenantBlockDialog extends Component {
    static template = "billo_platform.TenantBlockDialog";
    static components = { Dialog };
    static props = { tenant: Object, onDone: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ reason: this.props.tenant.overdue ? _t("Payment is overdue") : "", busy: false, error: "" });
    }
    get intro() {
        return _t("Nobody of “%s” will be able to sign in, and open sessions end. The data stays as it is.", this.props.tenant.name);
    }
    async confirm() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("billo.platform", "tenant_action", [this.props.tenant.id, "block", this.state.reason]);
            await this.props.onDone();
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}

/** Address, login and the first password of a firm. */
export class TenantCredentialsDialog extends Component {
    static template = "billo_platform.TenantCredentialsDialog";
    static components = { Dialog };
    static props = { tenant: Object, onChanged: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({ data: null, error: "", shown: false });
        onWillStart(async () => {
            try {
                this.state.data = await this.orm.call("billo.platform", "get_credentials", [this.props.tenant.id]);
            } catch (error) {
                this.state.error = errorMessage(error);
            }
        });
    }
    get intro() {
        return _t("Give these to the head of “%s”. Billo asks him to set his own password at the first sign-in.", this.props.tenant.name);
    }
    async copy(text) {
        try {
            await browser.navigator.clipboard.writeText(text);
            this.notification.add(_t("Copied."), { type: "success" });
        } catch {
            this.notification.add(_t("Copy it by hand: the browser did not allow copying."), { type: "warning" });
        }
    }
    async forget() {
        try {
            await this.orm.call("billo.platform", "forget_password", [this.props.tenant.id]);
            await this.props.onChanged();
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
}

/** What was done with a firm. */
export class TenantJobsDialog extends Component {
    static template = "billo_platform.TenantJobsDialog";
    static components = { Dialog };
    static props = { tenant: Object, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ jobs: null, error: "" });
        onWillStart(async () => {
            try {
                this.state.jobs = await this.orm.call("billo.platform", "get_jobs", [this.props.tenant.id]);
            } catch (error) {
                this.state.error = errorMessage(error);
            }
        });
    }
    jobLabel(job) {
        return job.state === "done" ? jobDone(job.kind) : jobLabel(job.kind);
    }
    formatDate(value) {
        return formatDate(value);
    }
}

/** Billo platform: the firms (customers) of the SaaS. */
export class BilloTenantsPage extends Component {
    static template = "billo_platform.TenantsPage";
    static components = { BilloIcon, BilloKpiCard, BilloPageHeader, BilloSearch, BilloState };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({ status: "loading", error: "", data: null, filter: "all", search: "" });
        useBilloLive(["platform"], () => this.state.status === "ready" && this.load(), { delay: 300 });
        this.timer = browser.setInterval(() => {
            if (this.state.status === "ready" && this.busy && !document.hidden) {
                this.load();
            }
        }, BUSY_POLL_MS);
        onWillUnmount(() => browser.clearInterval(this.timer));
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.state.data = await this.orm.call("billo.platform", "get_tenants", []);
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        }
    }
    get busy() {
        return this.state.data.tenants.some((t) => t.busy);
    }
    get kpis() {
        const s = this.state.data.summary;
        return [
            { key: "all", label: _t("Firms"), value: String(s.total), hint: _t("all customers"), icon: "store" },
            { key: "active", label: _t("Active"), value: String(s.active), hint: _t("working now"), icon: "check" },
            { key: "overdue", label: _t("Payment overdue"), value: String(s.overdue), hint: _t("active, date passed"), icon: "wallet" },
            { key: "monthly", label: _t("Monthly income"), value: formatSom(s.monthly),
              hint: _t("fees of active firms"), icon: "chart" },
        ];
    }
    get filters() {
        return [
            { key: "all", label: _t("All") },
            { key: "active", label: _t("Active") },
            { key: "overdue", label: _t("Payment overdue") },
            { key: "stopped", label: _t("Blocked and archived") },
        ];
    }
    get tenants() {
        const query = this.state.search.trim().toLowerCase();
        return this.state.data.tenants.filter((t) => {
            if (this.state.filter === "active" && t.state !== "active") {
                return false;
            }
            if (this.state.filter === "overdue" && !t.overdue) {
                return false;
            }
            if (this.state.filter === "stopped" && !["blocked", "archived"].includes(t.state)) {
                return false;
            }
            return !query || [t.name, t.code, t.admin_email, t.contact, t.phone].some((v) => (v || "").toLowerCase().includes(query));
        });
    }
    onSearch(value) {
        this.state.search = value || "";
    }
    setFilter(key) {
        if (this.filters.some((f) => f.key === key)) {
            this.state.filter = key;
        }
    }
    /** Address without the scheme: babyshop.billo.uz */
    host(tenant) {
        return tenant.url.replace(/^https?:\/\//, "");
    }
    planLabel(tenant) {
        return this.state.data.plans.find((p) => p.value === tenant.plan)?.label || tenant.plan;
    }
    money(value) {
        return formatSom(value);
    }
    formatDate(value) {
        return formatDate(value);
    }
    stateLabel(tenant) {
        return {
            creating: _t("Being created"),
            active: _t("Active"),
            blocked: _t("Blocked"),
            archived: _t("Archived"),
            failed: _t("Not created"),
        }[tenant.state];
    }
    stateClass(tenant) {
        return {
            creating: "billo-status--warning",
            active: "billo-status--success",
            blocked: "billo-status--danger",
            archived: "billo-status--danger",
            failed: "billo-status--danger",
        }[tenant.state];
    }
    jobText(tenant) {
        const job = tenant.job;
        if (!job) {
            return "";
        }
        if (job.state === "pending") {
            return _t("%s: in the queue", jobLabel(job.kind));
        }
        if (job.state === "running") {
            return _t("%s…", jobLabel(job.kind));
        }
        if (job.state === "failed") {
            return _t("%s: failed", jobLabel(job.kind));
        }
        return "";
    }

    // ------------------------------------------------------------- actions
    edit(tenant = null) {
        this.dialog.add(TenantDialog, {
            tenant: tenant || undefined,
            data: this.state.data,
            onSaved: async () => {
                this.notification.add(
                    tenant ? _t("Firm saved.") : _t("The firm is being created: it takes several minutes."),
                    { type: "success" });
                await this.load();
            },
        });
    }
    async run(tenant, action, message) {
        try {
            await this.orm.call("billo.platform", "tenant_action", [tenant.id, action]);
            this.notification.add(message, { type: "success" });
            await this.load();
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        }
    }
    confirmRun(tenant, action, title, body, confirmLabel, message) {
        this.dialog.add(ConfirmationDialog, {
            title, body, confirmLabel,
            confirm: () => this.run(tenant, action, message),
            cancel: () => {},
        });
    }
    block(tenant) {
        this.dialog.add(TenantBlockDialog, {
            tenant,
            onDone: async () => {
                this.notification.add(_t("Blocking is in the queue."), { type: "success" });
                await this.load();
            },
        });
    }
    unblock(tenant) {
        this.confirmRun(tenant, "unblock", _t("Unblock the firm"),
            _t("Employees of “%s” will be able to sign in again.", tenant.name), _t("Unblock"), _t("Unblocking is in the queue."));
    }
    backup(tenant) {
        this.run(tenant, "backup", _t("The backup is in the queue."));
    }
    update(tenant) {
        this.confirmRun(tenant, "update", _t("Update the firm"),
            _t("“%s” is backed up first, then its Billo modules are updated. The firm may be slow for a few minutes.", tenant.name),
            _t("Update"), _t("The update is in the queue."));
    }
    archive(tenant) {
        this.confirmRun(tenant, "archive", _t("Archive the firm"),
            _t("“%s” is backed up and closed for good: nobody can sign in. The data is NOT deleted.", tenant.name),
            _t("Archive"), _t("Archiving is in the queue."));
    }
    retry(tenant) {
        this.run(tenant, "create", _t("Creating again: it takes several minutes."));
    }
    credentials(tenant) {
        this.dialog.add(TenantCredentialsDialog, { tenant, onChanged: () => this.load() });
    }
    history(tenant) {
        this.dialog.add(TenantJobsDialog, { tenant });
    }
    updateAll() {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Update all firms"),
            body: _t("Every working firm is backed up and updated, one after another. Try a new version on a test firm first."),
            confirmLabel: _t("Update all"),
            confirm: async () => {
                try {
                    const count = await this.orm.call("billo.platform", "update_all", []);
                    this.notification.add(_t("In the queue: %s firm(s).", count), { type: "success" });
                    await this.load();
                } catch (error) {
                    this.notification.add(errorMessage(error), { type: "danger" });
                }
            },
            cancel: () => {},
        });
    }
    async sync() {
        try {
            await this.orm.call("billo.platform", "sync", []);
            this.notification.add(_t("Asking the server for its firms…"), { type: "success" });
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        }
    }
}

billoPages.add("platform_tenants", { component: BilloTenantsPage, icon: "store", group: "main", sequence: 5 });
