import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage, formatMln, formatMoney } from "@billo_web/core/utils";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { PolicyDialog } from "./policy_dialog";
import { BankReceiptDialog } from "./bank_receipt_dialog";
import { VendorBillDialog } from "./vendor_bill_dialog";
import { ExpenseDialog } from "./expense_dialog";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

/**
 * Extra tabs (1C exchange, billo_1c):
 * ``accountingTabs.add(key, { label, component, sequence, isVisible?(page) })``.
 */
export const accountingTabs = registry.category("billo_accounting_tabs");

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function periodLabel(period) {
    const [year, month] = period.split("-").map(Number);
    const names = [_t("January"), _t("February"), _t("March"), _t("April"), _t("May"), _t("June"), _t("July"),
        _t("August"), _t("September"), _t("October"), _t("November"), _t("December")];
    return `${names[month - 1] || MONTHS[month - 1]} ${year}`;
}

export { formatMln };

/** "Accounting" (design screens "Buxgalteriya"). */
export class BilloAccountingPage extends Component {
    static template = "billo_accounting.Page";
    static components = { BilloIcon, BilloPageHeader, BilloState, BilloKpiCard };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.state = useState({
            status: "loading", error: "", filters: null, companyId: false, period: "", tab: "overview",
            data: null, move: null, moveId: null, receiptError: "", billError: "", expenseError: "",
        });
        onWillStart(() => this.init());
    }
    async init() {
        try {
            const filters = await this.orm.call("billo.accounting", "get_filters", []);
            this.state.filters = filters;
            this.state.companyId = filters.default_company;
            this.state.period = filters.periods[0];
            await this.load();
        } catch (error) {
            this.fail(error);
        }
    }
    fail(error) {
        const kind = errorKind(error);
        this.state.status = kind === "validation" ? "error" : kind;
        this.state.error = errorMessage(error);
    }
    async load() {
        try {
            this.state.data = await this.orm.call("billo.accounting", "get_data", [this.state.companyId || false, this.state.period]);
            this.state.status = "ready";
        } catch (error) {
            this.fail(error);
        }
    }
    get tabs() {
        const base = [
            { key: "overview", label: _t("Overview") },
            { key: "entries", label: _t("Entries") },
            { key: "invoices", label: _t("Invoices") },
            { key: "cash_bank", label: _t("Cash and bank") },
            { key: "expenses", label: _t("Expenses") },
            { key: "statements", label: _t("Balance and profit") },
            { key: "taxes", label: _t("Tax reports") },
        ];
        const extra = accountingTabs.getEntries()
            .filter(([, tab]) => !tab.isVisible || tab.isVisible(this))
            .sort((a, b) => (a[1].sequence || 100) - (b[1].sequence || 100))
            .map(([key, tab]) => ({ key, label: tab.label, component: tab.component }));
        return [...base, ...extra];
    }
    get extraTab() {
        return this.tabs.find((t) => t.key === this.state.tab && t.component);
    }
    setTab(key) {
        this.state.tab = key;
        this.state.moveId = null;
    }
    async onCompany(ev) {
        this.state.companyId = Number(ev.target.value) || false;
        await this.load();
    }
    async onPeriod(ev) {
        this.state.period = ev.target.value;
        await this.load();
    }
    periodLabel(period) {
        return periodLabel(period);
    }
    money(value) {
        return formatMoney(value, this.state.data?.currency_id);
    }
    mln(value) {
        return formatMln(value);
    }
    date(value) {
        return value ? value.split("-").reverse().join(".") : "";
    }
    /** Part of the cost is not in the entries: it is an estimate from the sales. */
    get costEstimated() {
        return Boolean(this.state.data.pl.cogs_estimate);
    }
    openPolicy() {
        this.dialog.add(PolicyDialog, { companyId: this.state.companyId || false, onChanged: () => this.load() });
    }
    openReceipt(source) {
        this.dialog.add(BankReceiptDialog, {
            companyId: this.state.companyId || false,
            data: this.state.data.bank_receipts,
            journalId: source.journal_id,
            onChanged: () => this.load(),
        });
    }
    cancelReceipt(receipt) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Take the receipt back"),
            body: _t("The entry of this receipt is removed and its cash desk days wait for the bank again."),
            confirmLabel: _t("Take back"),
            cancelLabel: _t("Close"),
            confirm: async () => {
                try {
                    await this.orm.call("billo.accounting", "cancel_bank_receipt", [this.state.companyId || false, receipt.id]);
                    await this.load();
                } catch (error) {
                    this.state.receiptError = errorMessage(error);
                }
            },
            cancel: () => {},
        });
    }
    openBill(receipt) {
        this.state.billError = "";
        this.dialog.add(VendorBillDialog, {
            companyId: this.state.companyId || false,
            pickingId: receipt.id,
            onChanged: () => this.load(),
        });
    }
    /** Ask first, then call a supplier invoice method and reload. */
    confirmBill(title, body, confirmLabel, method, id) {
        this.state.billError = "";
        this.dialog.add(ConfirmationDialog, {
            title, body, confirmLabel,
            cancelLabel: _t("Close"),
            confirm: async () => {
                try {
                    await this.orm.call("billo.accounting", method, [this.state.companyId || false, id]);
                    await this.load();
                } catch (error) {
                    this.state.billError = errorMessage(error);
                }
            },
            cancel: () => {},
        });
    }
    skipBill(receipt) {
        this.confirmBill(_t("No supplier invoice"),
            _t("This receipt will no longer wait for a supplier invoice. Use it for opening stock and goods that came without an invoice."),
            _t("Remove from the list"), "skip_vendor_bill", receipt.id);
    }
    cancelBill(invoice) {
        this.confirmBill(_t("Take the invoice back"),
            _t("The invoice is cancelled and its receipt waits for a supplier invoice again."),
            _t("Take back"), "cancel_vendor_bill", invoice.id);
    }
    /** A new expense, or (with ``line``) what a cash-out of a cash desk was. */
    openExpense(line = null) {
        this.state.expenseError = "";
        this.dialog.add(ExpenseDialog, {
            companyId: this.state.companyId || false,
            ...(line ? { line } : {}),
            onChanged: () => this.load(),
        });
    }
    cancelExpense(row) {
        this.state.expenseError = "";
        const body = row.origin === "new"
            ? _t("The entry of this expense is removed.")
            : _t("The cash movement of the cash desk stays and waits for an explanation again.");
        this.dialog.add(ConfirmationDialog, {
            title: _t("Take the expense back"), body,
            confirmLabel: _t("Take back"),
            cancelLabel: _t("Close"),
            confirm: async () => {
                try {
                    await this.orm.call("billo.accounting", "cancel_expense", [this.state.companyId || false, row.id]);
                    await this.load();
                } catch (error) {
                    this.state.expenseError = errorMessage(error);
                }
            },
            cancel: () => {},
        });
    }
    get kpisExpenses() {
        const e = this.state.data.expenses;
        return [
            { key: "total", label: _t("Expenses of the period"), value: formatMln(e.total), hint: _t("so‘m"), icon: "file" },
            { key: "entered", label: _t("Entered here"), value: formatMln(e.entered), hint: _t("so‘m"), icon: "wallet" },
            { key: "other", label: _t("From other documents"), value: formatMln(e.other), hint: _t("so‘m · commission, invoices"), icon: "box" },
            { key: "pending", label: _t("Cash-outs not explained"), value: formatMln(e.pending_total),
              hint: e.pending.length ? _t("so‘m · %s movements", e.pending.length) : _t("so‘m"), icon: "chart" },
        ];
    }
    get kpisOverview() {
        const pl = this.state.data.pl;
        const costHint = this.costEstimated ? _t("so‘m · estimate") : _t("so‘m");
        return [
            { key: "revenue", label: _t("Sales revenue"), value: formatMln(pl.revenue), hint: _t("so‘m"), icon: "wallet" },
            { key: "cogs", label: _t("Cost of goods sold"), value: formatMln(pl.cogs), hint: costHint, icon: "box" },
            { key: "opex", label: _t("Operating expenses"), value: formatMln(pl.opex), hint: _t("so‘m"), icon: "chart" },
            { key: "profit", label: _t("Profit before tax"), value: formatMln(pl.profit), hint: _t("so‘m"), icon: "file" },
        ];
    }
    get kpisEntries() {
        const e = this.state.data.entries;
        return [
            { key: "debit", label: _t("Debit turnover"), value: formatMln(e.debit), hint: _t("posted entries"), icon: "wallet" },
            { key: "credit", label: _t("Credit turnover"), value: formatMln(e.credit), hint: _t("posted entries"), icon: "box" },
            { key: "docs", label: _t("Documents"), value: String(e.count), hint: _t("in the period"), icon: "chart" },
            { key: "diff", label: _t("Difference"), value: formatMln(e.difference), hint: _t("debit = credit"), icon: "file" },
        ];
    }
    get kpisCash() {
        const c = this.state.data.cash_bank;
        return [
            { key: "cash", label: _t("Cash balance"), value: formatMln(c.cash), hint: _t("so‘m"), icon: "wallet" },
            { key: "bank", label: _t("Bank balance"), value: formatMln(c.bank), icon: "box",
              hint: c.awaiting ? _t("so‘m · on the way: %s", formatMln(c.awaiting)) : _t("so‘m") },
            { key: "in", label: _t("Income in the period"), value: formatMln(c.in), hint: _t("so‘m"), icon: "chart" },
            { key: "out", label: _t("Expense in the period"), value: formatMln(c.out), hint: _t("so‘m"), icon: "file" },
        ];
    }
    get bars() {
        const pl = this.state.data.pl;
        const items = [
            { key: "revenue", label: _t("Revenue"), value: pl.revenue },
            { key: "cogs", label: _t("Cost"), value: pl.cogs },
            { key: "opex", label: _t("Expenses"), value: pl.opex },
            { key: "profit", label: _t("Profit"), value: pl.profit },
        ];
        const max = Math.max(1, ...items.map((i) => Math.abs(i.value)));
        return items.map((i) => ({ ...i, height: Math.max(2, Math.round((Math.abs(i.value) / max) * 100)) }));
    }
    get plRows() {
        const pl = this.state.data.pl;
        return [
            { label: _t("Sales revenue"), value: pl.revenue },
            { label: this.costEstimated ? _t("Cost of goods sold (estimate)") : _t("Cost of goods sold"), value: -pl.cogs },
            { label: _t("Gross profit"), value: pl.gross, strong: true },
            { label: _t("Other income"), value: pl.other_income },
            { label: _t("Operating expenses"), value: -pl.opex },
            { label: _t("Profit before tax"), value: pl.profit, strong: true },
        ];
    }
    get balanceRows() {
        const b = this.state.data.balance;
        return [
            { label: _t("Cash and bank"), value: b.cash },
            { label: _t("Stock and other current assets"), value: b.current },
            { label: _t("Receivables"), value: b.receivable },
            { label: _t("Non-current assets"), value: b.non_current },
            { label: _t("Total assets"), value: b.assets, strong: true },
            { label: _t("Liabilities"), value: b.liabilities },
            { label: _t("Equity"), value: b.equity },
            { label: _t("Total liabilities and equity"), value: b.liabilities_equity, strong: true },
        ];
    }
    async openMove(row) {
        if (this.state.moveId === row.id) {
            this.state.moveId = null;
            return;
        }
        this.state.moveId = row.id;
        this.state.move = await this.orm.call("billo.accounting", "get_move", [row.id]);
    }
    exportCsv(kind) {
        const rows = kind === "pl" ? this.plRows : this.balanceRows;
        const d = this.state.data;
        const lines = [[d.company, periodLabel(this.state.period)], [], [_t("Line"), _t("Amount")]]
            .concat(rows.map((r) => [r.label, r.value.toFixed(2)]));
        const csv = "\ufeff" + lines.map((l) => l.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(";")).join("\r\n");
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
        link.download = `billo-${kind === "pl" ? "foyda-zarar" : "balans"}-${this.state.period}.csv`;
        link.click();
        URL.revokeObjectURL(link.href);
    }
}

billoPages.add("accounting", { component: BilloAccountingPage, icon: "file", group: "finance", sequence: 40 });
