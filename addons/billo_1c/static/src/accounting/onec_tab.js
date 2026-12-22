import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { errorMessage } from "@billo_web/core/utils";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";
import { accountingTabs, periodLabel } from "@billo_accounting/pages/accounting/accounting_page";

/** "1C exchange" tab of the Accounting page (design "Buxgalteriya • 1C almashuv"). */
export class OnecTab extends Component {
    static template = "billo_1c.Tab";
    static components = { BilloKpiCard };
    static props = { companyId: [Number, Boolean], period: String, data: Object, filters: Object };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ info: null, busy: false, error: "", message: "", settings: false, form: {}, notes: {} });
        onWillStart(() => this.load(this.props));
        onWillUpdateProps((next) => this.load(next));
    }
    async load(props) {
        this.state.error = "";
        try {
            this.state.info = await this.orm.call("billo.onec.package", "get_exchange", [props.companyId || false, props.period]);
            const s = this.state.info.settings;
            this.state.form = s ? { ...s } : {};
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
    get companyName() {
        return this.props.filters.companies.find((c) => c.id === this.props.companyId)?.name || "";
    }
    periodLabel(p) {
        return periodLabel(p);
    }
    get kpis() {
        const p = this.state.info?.preview;
        const packages = this.state.info?.packages.length || 0;
        return [
            { key: "moves", label: _t("Entries"), value: String(p?.moves ?? "—"), hint: _t("to export"), icon: "fa-money" },
            { key: "invoices", label: _t("Invoices"), value: String(p?.invoices ?? "—"), hint: _t("to export"), icon: "fa-file-text-o" },
            { key: "cash", label: _t("Cash and bank"), value: String(p?.cash_bank ?? "—"), hint: _t("to export"), icon: "fa-university" },
            { key: "packages", label: _t("Packages"), value: String(packages), hint: _t("prepared"), icon: "fa-archive" },
        ];
    }
    async run(fn) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        this.state.message = "";
        try {
            await fn();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    prepare() {
        return this.run(async () => {
            const result = await this.orm.call("billo.onec.package", "prepare", [this.props.companyId, this.props.period]);
            this.state.message = result.repeated
                ? _t("Nothing changed since %s: the same package is used.", result.name)
                : _t("Package %s is prepared.", result.name);
            await this.load(this.props);
        });
    }
    imported(pkg) {
        return this.run(async () => {
            await this.orm.call("billo.onec.package", "mark_imported", [pkg.id, this.state.notes[pkg.id] || ""]);
            await this.load(this.props);
        });
    }
    onNote(pkg, ev) {
        this.state.notes[pkg.id] = ev.target.value;
    }
    toggleSettings() {
        this.state.settings = !this.state.settings;
    }
    saveSettings() {
        return this.run(async () => {
            await this.orm.call("billo.onec.package", "save_settings", [this.props.companyId, this.state.form]);
            this.state.settings = false;
            await this.load(this.props);
        });
    }
    money(value) {
        return Math.round(value || 0).toLocaleString("ru-RU").replace(/\u00a0/g, " ");
    }
}

accountingTabs.add("onec", { label: _t("1C exchange"), component: OnecTab, sequence: 70 });
