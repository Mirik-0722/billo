import { useBilloLive } from "@billo_web/core/live";
import { Component, onWillStart, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { formatFloat } from "@web/views/fields/formatters";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage, formatDelta, formatMln, formatMoney } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloTable } from "@billo_web/components/table/billo_table";
import { BilloOrdersDialog } from "./orders_dialog";

const FILTER_STORAGE_KEY = "billo.dashboard.filters";

export class BilloDashboardPage extends Component {
    static template = "billo_dashboard.DashboardPage";
    static components = { BilloIcon, BilloKpiCard, BilloPageHeader, BilloState, BilloTable };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.billo = useService("billo");
        this.notification = useService("notification");
        const saved = this.restoreFilters();
        this.state = useState({
            status: "loading",
            error: "",
            filters: null,
            data: null,
            busy: false,
            exporting: false,
            period: saved.period || "today",
            dateFrom: saved.dateFrom || "",
            dateTo: saved.dateTo || "",
            companyId: "",
            configId: "",
        });
        this.seq = 0;
        // Figures follow the cash desks: every sale or return refreshes them.
        useBilloLive(["sales"], () => this.state.status === "ready" && this.load());
        onWillStart(async () => {
            try {
                this.state.filters = await this.orm.call("billo.dashboard", "get_filters", []);
                if (!this.state.dateFrom) {
                    this.state.dateFrom = this.state.dateTo = this.state.filters.today;
                }
            } catch (error) {
                this.setError(error);
                return;
            }
            await this.load();
        });
    }

    // --------------------------------------------------------------- filters
    restoreFilters() {
        try {
            return JSON.parse(browser.sessionStorage.getItem(FILTER_STORAGE_KEY) || "{}");
        } catch {
            return {};
        }
    }
    saveFilters() {
        const { period, dateFrom, dateTo } = this.state;
        browser.sessionStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify({ period, dateFrom, dateTo }));
    }
    get periods() {
        return [
            { key: "today", label: _t("Today") },
            { key: "yesterday", label: _t("Yesterday") },
            { key: "week", label: _t("This week") },
            { key: "month", label: _t("This month") },
            { key: "custom", label: _t("Period") },
        ];
    }
    get configs() {
        const configs = this.state.filters?.configs || [];
        return this.state.companyId
            ? configs.filter((c) => c.company_id === Number(this.state.companyId))
            : configs;
    }
    get params() {
        const custom = this.state.period === "custom";
        return {
            period: this.state.period,
            date_from: custom ? this.state.dateFrom : null,
            date_to: custom ? this.state.dateTo : null,
            company_ids: this.state.companyId ? [Number(this.state.companyId)] : null,
            config_ids: this.state.configId ? [Number(this.state.configId)] : null,
        };
    }
    isSelected(id, value) {
        return String(id) === String(value);
    }
    onPeriodChange(ev) {
        this.setPeriod(ev.target.value);
    }
    setPeriod(period) {
        this.state.period = period;
        this.saveFilters();
        if (period !== "custom") {
            this.load();
        }
    }
    onDateChange(field, ev) {
        this.state[field] = ev.target.value;
        this.saveFilters();
        if (this.state.dateFrom && this.state.dateTo) {
            this.load();
        }
    }
    onCompanyChange(ev) {
        this.state.companyId = ev.target.value;
        this.state.configId = "";
        this.load();
    }
    onConfigChange(ev) {
        this.state.configId = ev.target.value;
        this.load();
    }

    // ------------------------------------------------------------------ data
    setError(error) {
        const kind = errorKind(error);
        this.state.status = kind === "validation" ? "error" : kind;
        this.state.error = errorMessage(error);
    }
    async load() {
        const seq = ++this.seq;
        this.state.busy = true;
        try {
            const data = await this.orm.call("billo.dashboard", "get_data", [], this.params);
            if (seq === this.seq) {
                this.state.data = data;
                this.state.status = "ready";
                this.state.error = "";
            }
        } catch (error) {
            if (seq === this.seq) {
                if (this.state.data && errorKind(error) === "validation") {
                    // Keep the last figures, show the filter problem.
                    this.notification.add(errorMessage(error), { type: "warning" });
                } else {
                    this.setError(error);
                }
            }
        } finally {
            if (seq === this.seq) {
                this.state.busy = false;
            }
        }
    }

    // ------------------------------------------------------------ formatting
    money(value) {
        return formatMoney(value, this.state.data?.currency_id);
    }
    mln(value) {
        return formatMln(value);
    }
    get compareLabel() {
        return {
            today: _t("vs yesterday"),
            yesterday: _t("vs the day before"),
            week: _t("vs last week"),
            month: _t("vs last month"),
        }[this.state.period] || _t("vs previous period");
    }
    hint(current, previous, label) {
        const delta = formatDelta(current, previous);
        return delta ? `${delta}  ${label}` : label;
    }
    get kpis() {
        const k = this.state.data.kpi;
        const p = this.state.data.previous || {};
        const newDiff = k.new_customers - (p.new_customers || 0);
        return [
            { key: "sales", label: _t("Total sales"), value: formatMln(k.sales), icon: "wallet", orders: "sales",
              hint: this.hint(k.sales, p.sales, this.compareLabel) },
            { key: "receipts", label: _t("Number of sales"), value: String(k.receipts), icon: "receipt", orders: "sales",
              hint: this.hint(k.receipts, p.receipts, _t("receipts")) },
            { key: "average", label: _t("Average receipt"), value: formatMln(k.average), icon: "chart", orders: "sales",
              hint: this.hint(k.average, p.average, _t("so‘m")) },
            { key: "new_customers", label: _t("New customers"), value: String(k.new_customers), icon: "users",
              hint: `${newDiff >= 0 ? "+" : "−"}${Math.abs(newDiff)}  ${this.periodWord}` },
        ];
    }
    get periodWord() {
        return {
            today: _t("today"),
            yesterday: _t("yesterday"),
            week: _t("this week"),
            month: _t("this month"),
        }[this.state.period] || _t("in the period");
    }
    get maxBranch() {
        return Math.max(1, ...this.state.data.branches.map((b) => Math.abs(b.net)));
    }
    branchWidth(branch) {
        return `${Math.max(0, (branch.net / this.maxBranch) * 100).toFixed(1)}%`;
    }
    get maxDay() {
        return Math.max(1, ...this.state.data.daily.map((d) => d.net));
    }
    dayHeight(day) {
        return `${Math.max(day.net > 0 ? 3 : 0, (day.net / this.maxDay) * 100).toFixed(1)}%`;
    }
    weekday(day) {
        return [_t("Mo"), _t("Tu"), _t("We"), _t("Th"), _t("Fr"), _t("Sa"), _t("Su")][day.weekday];
    }
    get chartLabel() {
        return this.state.data.daily.map((d) => `${this.weekday(d)}: ${this.money(d.net)}`).join(", ");
    }
    get doneLabel() {
        return _t("Completed");
    }
    get refundLabel() {
        return _t("Refund");
    }
    lowLabel(item) {
        const qty = formatFloat(item.free, { digits: [16, 3], trailingZeros: false });
        return `${qty} ${item.uom} · ${item.warehouse}`;
    }
    get canOpenCashDesk() {
        return Boolean(this.billo.menuFor("cash_desks"));
    }
    openCashDesk() {
        this.billo.openPage("cash_desks");
    }
    get recentColumns() {
        const sameDay = this.state.data.period.first === this.state.data.period.last;
        const when = (r) => (sameDay ? deserializeDateTime(r.date).toFormat("HH:mm")
            : formatDateTime(deserializeDateTime(r.date), { showSeconds: false }));
        return [
            { name: "name", label: _t("Receipt"), class: "fw-semibold", format: (r) => r.reference || r.name },
            { name: "company", label: _t("Branch") },
            { name: "date", label: _t("Time"), class: "billo-num", format: when },
            { name: "payment", label: _t("Payment") },
            { name: "amount", label: _t("Amount"), slot: true },
            { name: "state", label: _t("Status"), slot: true },
        ];
    }

    // ------------------------------------------------------------- drilldown
    // Everything opens inside Billo: a dialog for orders, a Billo section for stock.
    openOrders(kind, title, companyId = null) {
        this.dialog.add(BilloOrdersDialog, {
            title,
            query: { ...this.params, kind, company_id: companyId },
        });
    }
    kpiClick(kpi) {
        if (kpi.orders) {
            return () => this.openOrders(kpi.orders, kpi.label);
        }
        if (kpi.page && this.billo.menuFor(kpi.page)) {
            return () => this.billo.openPage(kpi.page);
        }
        return undefined;
    }
    openOrder(row) {
        this.dialog.add(BilloOrdersDialog, { title: row.name, orderId: row.id });
    }
    openBranch(branch) {
        this.openOrders("orders", branch.name, branch.id);
    }

    async exportCsv() {
        if (this.state.exporting) {
            return;
        }
        this.state.exporting = true;
        try {
            const result = await this.orm.call("billo.dashboard", "export_csv", [], this.params);
            const blob = new Blob([result.content], { type: "text/csv;charset=utf-8" });
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = result.filename;
            document.body.appendChild(link);
            link.click();
            link.remove();
            URL.revokeObjectURL(url);
            if (result.truncated) {
                this.notification.add(_t("Only the first 20 000 orders were exported. Choose a shorter period."), {
                    type: "warning",
                });
            }
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        } finally {
            this.state.exporting = false;
        }
    }
}

billoPages.add("dashboard", { component: BilloDashboardPage, icon: "home", group: "main", sequence: 10 });
