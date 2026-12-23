import { useBilloLive } from "@billo_web/core/live";
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { formatInteger } from "@web/views/fields/formatters";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage, newRequestKey } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";

function som(value) {
    return `${formatInteger(Math.round(value || 0))}\u00a0${_t("so‘m")}`;
}

function signed(value) {
    const text = som(Math.abs(value));
    return value > 0 ? `+${text}` : value < 0 ? `−${text}` : text;
}

const KIND_LABELS = {
    accrual: _t("Accrued"),
    redeem: _t("Spent"),
    reversal: _t("Return"),
    expire: _t("Expired"),
    adjustment: _t("Adjustment"),
    reserve: _t("Reserved"),
    release: _t("Released"),
};

/** "Bonus rules" (head of the network). */
export class LoyaltyRulesDialog extends Component {
    static template = "billo_loyalty.RulesDialog";
    static components = { Dialog };
    static props = { rule: Object, onSaved: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        const r = this.props.rule;
        this.state = useState({
            form: {
                enabled: r.enabled, accrual_percent: r.accrual_percent, point_value: r.point_value,
                min_order: r.min_order, max_redeem_percent: r.max_redeem_percent, expiry_days: r.expiry_days,
                rounding: r.rounding, reserve_minutes: r.reserve_minutes,
            },
            categIds: r.excluded_categ_ids.map((c) => c.id),
            products: [...r.excluded_products],
            categories: [],
            query: "",
            found: [],
            busy: false,
            error: "",
        });
        onWillStart(async () => {
            const options = await this.orm.call("billo.loyalty", "rule_options", [""]);
            this.state.categories = options.categories;
        });
    }
    toggleCateg(id) {
        const ids = this.state.categIds;
        this.state.categIds = ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id];
    }
    hasCateg(id) {
        return this.state.categIds.includes(id);
    }
    async searchProducts(ev) {
        this.state.query = ev.target.value;
        const query = this.state.query.trim();
        if (query.length < 2) {
            this.state.found = [];
            return;
        }
        const options = await this.orm.call("billo.loyalty", "rule_options", [query]);
        if (this.state.query.trim() === query) {
            this.state.found = options.products.filter((p) => !this.state.products.some((x) => x.id === p.id));
        }
    }
    addProduct(product) {
        this.state.products.push(product);
        this.state.found = this.state.found.filter((p) => p.id !== product.id);
    }
    removeProduct(product) {
        this.state.products = this.state.products.filter((p) => p.id !== product.id);
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("billo.loyalty", "save_rule", [{
                ...this.state.form,
                excluded_categ_ids: this.state.categIds,
                excluded_product_ids: this.state.products.map((p) => p.id),
            }]);
            await this.props.onSaved();
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}

/** "Loyalty program" (design screen "Sodiqlik dasturi"). */
export class BilloLoyaltyPage extends Component {
    static template = "billo_loyalty.LoyaltyPage";
    static components = { BilloIcon, BilloPageHeader, BilloState, BilloKpiCard };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({
            status: "loading", error: "", data: null, dateFrom: "", dateTo: "", busy: false,
            phone: "", customer: null, customerError: "", adjustPoints: "", adjustReason: "", adjusting: false,
        });
        useBilloLive(["sales"], () => this.state.status === "ready" && this.load());
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.state.data = await this.orm.call("billo.loyalty", "get_dashboard", [this.state.dateFrom || false, this.state.dateTo || false]);
            this.state.dateFrom = this.state.data.date_from;
            this.state.dateTo = this.state.data.date_to;
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            if (this.state.status === "ready") {
                this.notification.add(errorMessage(error), { type: "danger" });
                return;
            }
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        }
    }
    get kpis() {
        const k = this.state.data.kpi;
        const pv = this.state.data.point_value;
        return [
            { key: "customers", label: _t("Customers with bonus"), value: formatInteger(k.customers), hint: _t("one network"), icon: "users" },
            { key: "active", label: _t("Active bonus"), value: formatInteger(Math.round(k.active_points * pv)), hint: _t("so‘m"), icon: "gift" },
            { key: "earned", label: _t("Accrued"), value: formatInteger(Math.round(k.earned * pv)), hint: _t("in the period"), icon: "plus" },
            { key: "spent", label: _t("Spent"), value: formatInteger(Math.round(k.spent * pv)), hint: _t("in the period"), icon: "wallet" },
        ];
    }
    get rule() {
        return this.state.data.rule;
    }
    percent(value) {
        return `${Number((value || 0).toFixed(2))}%`;
    }
    kindLabel(kind) {
        return KIND_LABELS[kind] || kind;
    }
    kindClass(move) {
        return move.points >= 0 ? "billo-loyalty__op--plus" : "billo-loyalty__op--minus";
    }
    points(move) {
        return signed(move.points * this.state.data.point_value);
    }
    money(value) {
        return som(value * this.state.data.point_value);
    }
    date(value) {
        return value ? formatDateTime(deserializeDateTime(value)) : "";
    }
    openRules() {
        this.dialog.add(LoyaltyRulesDialog, {
            rule: this.rule,
            onSaved: async () => {
                this.notification.add(_t("Bonus rules saved."), { type: "success" });
                await this.load();
            },
        });
    }
    async onPeriod() {
        this.state.busy = true;
        await this.load();
        this.state.busy = false;
    }
    async findCustomer() {
        this.state.customerError = "";
        this.state.customer = null;
        try {
            const result = await this.orm.call("billo.loyalty", "get_customer", [this.state.phone]);
            if (!result.found) {
                this.state.customerError = _t("No customer with this phone number.");
                return;
            }
            this.state.customer = result;
            this.state.adjustKey = newRequestKey();
        } catch (error) {
            this.state.customerError = errorMessage(error);
        }
    }
    async adjust() {
        if (this.state.adjusting) {
            return;
        }
        this.state.adjusting = true;
        this.state.customerError = "";
        try {
            const pv = this.state.customer.point_value || 1;
            const points = Math.round(Number(String(this.state.adjustPoints).replace(/\s/g, "").replace(",", ".")) / pv);
            this.state.customer = await this.orm.call("billo.loyalty", "adjust", [
                this.state.customer.partner_id, points, this.state.adjustReason, this.state.adjustKey,
            ]);
            this.state.adjustPoints = "";
            this.state.adjustReason = "";
            this.state.adjustKey = newRequestKey();
            this.notification.add(_t("The balance is corrected."), { type: "success" });
            await this.load();
        } catch (error) {
            this.state.customerError = errorMessage(error);
        } finally {
            this.state.adjusting = false;
        }
    }
}

billoPages.add("loyalty", { component: BilloLoyaltyPage, icon: "gift", group: "finance", sequence: 20 });
