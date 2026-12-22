import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { Dialog } from "@web/core/dialog/dialog";
import { formatFloat } from "@web/core/utils/numbers";
import { useService } from "@web/core/utils/hooks";
import { errorKind, errorMessage, formatMoney } from "@billo_web/core/utils";
import { BilloPager } from "@billo_web/components/pager/billo_pager";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloTable } from "@billo_web/components/table/billo_table";

/**
 * Drill-down for the dashboard, inside Billo (no Odoo screen): the orders
 * behind a figure, and the detail of one receipt.
 *
 * props.query: { kind, company_id?, ...dashboard filters } -> order list
 * props.orderId: open one receipt directly
 */
export class BilloOrdersDialog extends Component {
    static template = "billo_dashboard.OrdersDialog";
    static components = { Dialog, BilloPager, BilloState, BilloTable };
    static props = {
        title: String,
        query: { type: Object, optional: true },
        orderId: { type: Number, optional: true },
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.state = useState({
            status: "loading",
            error: "",
            list: null,
            order: null,
            // Receipts opened from the list or through refund links.
            history: [],
            busy: false,
        });
        onWillStart(() => (this.props.orderId ? this.openOrder(this.props.orderId) : this.loadList(0)));
    }

    // ------------------------------------------------------------------ data
    fail(error) {
        this.state.status = errorKind(error) === "validation" ? "error" : errorKind(error);
        this.state.error = errorMessage(error);
    }
    async loadList(offset) {
        this.state.busy = true;
        try {
            this.state.list = await this.orm.call("billo.dashboard", "get_orders", [], {
                ...this.props.query,
                offset,
            });
            this.state.status = "ready";
        } catch (error) {
            this.fail(error);
        } finally {
            this.state.busy = false;
        }
    }
    async openOrder(orderId) {
        this.state.busy = true;
        try {
            const order = await this.orm.call("billo.dashboard", "get_order", [orderId]);
            if (this.state.order) {
                this.state.history.push(this.state.order);
            }
            this.state.order = order;
            this.state.status = "ready";
        } catch (error) {
            this.fail(error);
        } finally {
            this.state.busy = false;
        }
    }
    back() {
        this.state.order = this.state.history.pop() || null;
        this.state.status = "ready";
    }
    retry() {
        this.state.status = "loading";
        return this.props.orderId && !this.state.list
            ? this.openOrder(this.props.orderId)
            : this.loadList(this.state.list?.offset || 0);
    }

    // ----------------------------------------------------------- formatting
    get title() {
        return this.state.order ? this.state.order.name : this.props.title;
    }
    get canGoBack() {
        return Boolean(this.state.order && (this.state.history.length || this.state.list));
    }
    money(value, currencyId) {
        return formatMoney(value, currencyId || this.state.order?.currency_id || this.state.list?.currency_id);
    }
    date(value) {
        return value ? formatDateTime(deserializeDateTime(value)) : "";
    }
    qty(line) {
        const qty = formatFloat(line.qty, { trailingZeros: false });
        return line.uom ? `${qty} ${line.uom}` : qty;
    }
    get listColumns() {
        return [
            { name: "date", label: _t("Time"), class: "billo-num", format: (r) => this.date(r.date) },
            { name: "name", label: _t("Order"), class: "fw-semibold" },
            { name: "company", label: _t("Branch") },
            { name: "config", label: _t("Cash desk") },
            { name: "partner", label: _t("Customer") },
            { name: "amount", label: _t("Total"), align: "end", slot: true },
        ];
    }
    get lineColumns() {
        return [
            { name: "product", label: _t("Product") },
            { name: "qty", label: _t("Quantity"), align: "end", class: "billo-num", format: (l) => this.qty(l) },
            { name: "price_unit", label: _t("Price"), align: "end", class: "billo-num", format: (l) => this.money(l.price_unit) },
            { name: "discount", label: _t("Discount"), align: "end", class: "billo-num",
              format: (l) => (l.discount ? `${formatFloat(l.discount, { trailingZeros: false })}%` : "") },
            { name: "total", label: _t("Total"), align: "end", class: "billo-num fw-semibold", format: (l) => this.money(l.total) },
        ];
    }
    stateLabel(state) {
        return { paid: _t("Paid"), done: _t("Posted"), invoiced: _t("Invoiced"), cancel: _t("Cancelled"), draft: _t("New") }[state] || state;
    }
}
