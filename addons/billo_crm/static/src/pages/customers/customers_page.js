import { useBilloLive } from "@billo_web/core/live";
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { formatInteger } from "@web/views/fields/formatters";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage, formatMln, formatMoney } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";
import { BilloSearch } from "@billo_web/components/search/billo_search";
import { BilloPager } from "@billo_web/components/pager/billo_pager";
import { CustomerDialog, CustomerEditDialog } from "./customer_dialogs";

/** Customers (design screen "Mijozlar", B06). */
export class BilloCustomersPage extends Component {
    static template = "billo_crm.CustomersPage";
    static components = { BilloIcon, BilloPageHeader, BilloState, BilloKpiCard, BilloSearch, BilloPager };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({ status: "loading", error: "", data: null, query: "", offset: 0, busy: false, exporting: false });
        useBilloLive(["sales"], () => this.state.status === "ready" && !this.state.busy && this.load());
        onWillStart(() => this.load());
    }
    async load() {
        this.state.busy = true;
        try {
            this.state.data = await this.orm.call("billo.crm", "get_customers", [this.state.query, this.state.offset]);
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    onSearch(query) {
        this.state.query = query;
        this.state.offset = 0;
        this.load();
    }
    onPage(offset) {
        this.state.offset = offset;
        this.load();
    }
    count(value) {
        return _t("%(count)s purchases", { count: value || 0 });
    }
    money(value) {
        return formatMoney(value || 0, this.state.data.currency_id);
    }
    get kpis() {
        const k = this.state.data.kpi;
        return [
            { key: "total", label: _t("All customers"), value: formatInteger(k.total), icon: "users", hint: _t("registered") },
            { key: "active", label: _t("Active customers"), value: formatInteger(k.active), icon: "users", hint: _t("last 30 days") },
            { key: "new", label: _t("New customers"), value: formatInteger(k.new_today), icon: "plus", hint: _t("today") },
            {
                key: "bonus",
                label: _t("Bonus balance"),
                value: k.bonus === null ? "—" : formatMln(k.bonus),
                icon: "gift",
                hint: k.bonus === null ? _t("loyalty programme is not connected yet") : _t("so‘m"),
            },
        ];
    }
    open(customer) {
        this.dialog.add(CustomerDialog, {
            customerId: customer.id,
            canMerge: this.state.data.can_merge,
            onChanged: () => this.load(),
        });
    }
    add() {
        this.dialog.add(CustomerEditDialog, {
            onSaved: async (saved) => {
                this.notification.add(_t("Customer added."), { type: "success" });
                await this.load();
                this.open(saved);
            },
        });
    }
    async exportCsv() {
        if (this.state.exporting) {
            return;
        }
        this.state.exporting = true;
        try {
            const content = await this.orm.call("billo.crm", "export_customers", [this.state.query]);
            const blob = new Blob(["\ufeff" + content], { type: "text/csv;charset=utf-8" });
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = "billo-customers.csv";
            document.body.appendChild(link);
            link.click();
            link.remove();
            URL.revokeObjectURL(url);
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        } finally {
            this.state.exporting = false;
        }
    }
}

billoPages.add("customers", { component: BilloCustomersPage, icon: "users", group: "finance", sequence: 10 });
