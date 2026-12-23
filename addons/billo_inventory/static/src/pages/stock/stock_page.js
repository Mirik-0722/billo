import { useBilloLive } from "@billo_web/core/live";
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { formatDateTime, deserializeDateTime } from "@web/core/l10n/dates";
import { formatFloat, formatInteger } from "@web/views/fields/formatters";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloPager } from "@billo_web/components/pager/billo_pager";
import { BilloSearch } from "@billo_web/components/search/billo_search";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloTable } from "@billo_web/components/table/billo_table";
import { StockDocumentDialog } from "./stock_document_dialog";
import { StockDocumentView } from "./stock_document_view";
import { TransferDialog } from "./transfer_dialog";
import { TRANSFER_TONE, TransferView } from "./transfer_view";

const PAGE_SIZE = 50;
const qty = (value) => formatFloat(value, { digits: [16, 3], trailingZeros: false });
const dt = (value) => (value ? formatDateTime(deserializeDateTime(value)) : "");

const STATE_TONE = { done: "success", cancel: "danger", assigned: "primary", draft: "", waiting: "warning", confirmed: "warning" };

export class BilloStockPage extends Component {
    static template = "billo_inventory.StockPage";
    static components = { BilloIcon, BilloKpiCard, BilloPageHeader, BilloPager, BilloSearch, BilloState, BilloTable };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.billo = useService("billo");
        this.state = useState({
            tab: "stock", // stock | lots | transfers | documents | adjustments
            lotFilter: "all",
            status: "loading",
            error: "",
            options: null,
            records: [],
            total: 0,
            offset: 0,
            query: "",
            onlyLow: false,
            kind: "all",
            busy: false,
            summary: null,
        });
        this.seq = 0;
        // Stock follows receipts, transfers and sales as they happen.
        useBilloLive(["stock", "products"], () => this.state.status === "ready" && Promise.all([this.load(), this.loadSummary()]));
        onWillStart(async () => {
            if (!this.billo.state.warehouseId) {
                this.state.status = "no_warehouse";
                return;
            }
            try {
                this.state.options = await this.orm.call("billo.inventory", "get_options", [
                    this.billo.state.warehouseId,
                ]);
            } catch (error) {
                this.setError(error);
                return;
            }
            await Promise.all([this.load(), this.loadSummary()]);
        });
    }

    get warehouse() {
        return this.billo.warehouse;
    }
    get options() {
        return this.state.options || {};
    }
    get kpis() {
        const k = this.state.summary;
        return [
            { key: "warehouses", label: _t("Warehouses"), value: formatInteger(k.warehouses),
              hint: _t("%(count)s branches", { count: k.branches }), icon: "stock" },
            { key: "total", label: _t("Total stock"), value: qty(k.total_qty), hint: _t("in this warehouse, pcs"), icon: "box" },
            { key: "low", label: _t("Low stock"), value: formatInteger(k.low), hint: _t("needs restocking"), icon: "info",
              onClick: () => this.showLow() },
            { key: "receipts", label: _t("Receipts"), value: formatInteger(k.receipts_month), hint: _t("this month"),
              icon: "truck", onClick: () => this.selectTab("documents") },
        ];
    }
    get countLabel() {
        return _t("%(count)s rows", { count: formatInteger(this.state.total) });
    }
    get tabs() {
        return [
            { key: "stock", label: _t("Stock"), icon: "fa-cubes" },
            { key: "lots", label: _t("Lots and expiry"), icon: "fa-calendar-times-o" },
            { key: "transfers", label: _t("Transfers"), icon: "fa-exchange" },
            { key: "documents", label: _t("Documents"), icon: "fa-file-text-o" },
            { key: "adjustments", label: _t("Inventory adjustments"), icon: "fa-balance-scale" },
        ];
    }
    get kinds() {
        return [
            { key: "all", label: _t("All") },
            { key: "incoming", label: _t("Receipts") },
            { key: "outgoing", label: _t("Deliveries") },
            { key: "internal", label: _t("Internal transfers") },
        ];
    }
    get lotFilters() {
        return [
            { key: "all", label: _t("All lots") },
            { key: "near", label: _t("Expiring soon") },
            { key: "expired", label: _t("Expired") },
        ];
    }
    get columns() {
        if (this.state.tab === "lots") {
            return [
                { name: "product", label: _t("Product"), class: "fw-semibold" },
                { name: "lot", label: _t("Lot"), class: "billo-num" },
                { name: "expiration_date", label: _t("Expiry date"), class: "billo-num", slot: true },
                { name: "qty", label: _t("Quantity"), align: "end", class: "billo-num", format: (r) => `${qty(r.qty)} ${r.uom}` },
            ];
        }
        if (this.state.tab === "transfers") {
            return [
                { name: "name", label: _t("Transfer"), class: "fw-semibold" },
                { name: "route", label: _t("Route"), slot: true },
                { name: "date", label: _t("Date"), class: "billo-num", format: (r) => dt(r.date) },
                { name: "qty", label: _t("Quantity"), align: "end", class: "billo-num", format: (r) => qty(r.qty) },
                { name: "state", label: _t("Status"), slot: true },
            ];
        }
        if (this.state.tab === "stock") {
            return [
                { name: "name", label: _t("Product"), slot: true },
                { name: "on_hand", label: _t("On hand"), class: "billo-num", format: (r) => `${qty(r.on_hand)} ${r.uom}` },
                { name: "reserved", label: _t("Reserved"), class: "billo-num", format: (r) => `${qty(r.reserved)} ${r.uom}` },
                { name: "free", label: _t("Free"), class: "billo-num", slot: true },
                { name: "status", label: _t("Status"), slot: true },
            ];
        }
        if (this.state.tab === "documents") {
            return [
                { name: "name", label: _t("Document"), class: "fw-semibold" },
                { name: "kind_label", label: _t("Type") },
                { name: "partner", label: _t("Partner") },
                { name: "user", label: _t("Responsible") },
                { name: "date", label: _t("Date"), class: "billo-num", format: (r) => dt(r.date_done || r.scheduled_date) },
                { name: "note", label: _t("Reason"), class: "billo-ellipsis" },
                { name: "state", label: _t("Status"), slot: true },
            ];
        }
        return [
            { name: "date", label: _t("Date"), class: "billo-num", format: (r) => dt(r.date) },
            { name: "product", label: _t("Product") },
            { name: "qty", label: _t("Quantity"), align: "end", class: "billo-num", format: (r) => `${r.qty > 0 ? "+" : ""}${qty(r.qty)} ${r.uom}` },
            { name: "reason", label: _t("Reason") },
            { name: "user", label: _t("Responsible") },
        ];
    }
    get emptyMessage() {
        if (this.state.tab === "stock") {
            if (this.state.query) {
                return _t('No stock for "%(query)s" in this warehouse.', { query: this.state.query });
            }
            return this.state.onlyLow
                ? _t("No product is running low.")
                : _t("This warehouse is empty. Register a receipt or an opening balance.");
        }
        if (this.state.tab === "lots") {
            return this.state.lotFilter === "all"
                ? _t("No product with lots in this warehouse.")
                : _t("No lot in this list.");
        }
        if (this.state.tab === "transfers") {
            return _t("No transfers yet.");
        }
        return this.state.tab === "documents" ? _t("No documents yet.") : _t("No inventory adjustments yet.");
    }
    formatQty(value) {
        return qty(value);
    }
    stateTone(row) {
        if (this.state.tab === "transfers") {
            return TRANSFER_TONE[row.state] || "";
        }
        return STATE_TONE[row.state] || "";
    }
    lotLabel(row) {
        if (row.status === "expired") {
            return _t("expired");
        }
        if (row.days_left !== false && row.status === "near") {
            return _t("%(days)s days left", { days: row.days_left });
        }
        return "";
    }

    setError(error) {
        const kind = errorKind(error);
        this.state.status = kind === "validation" ? "error" : kind;
        this.state.error = errorMessage(error);
    }

    async load() {
        const seq = ++this.seq;
        const warehouseId = this.billo.state.warehouseId;
        this.state.busy = true;
        if (!this.state.records.length) {
            this.state.status = "loading";
        }
        try {
            let result;
            const paging = { offset: this.state.offset, limit: PAGE_SIZE };
            if (this.state.tab === "stock") {
                result = await this.orm.call("billo.inventory", "get_stock", [warehouseId], {
                    query: this.state.query,
                    only_low: this.state.onlyLow,
                    ...paging,
                });
            } else if (this.state.tab === "lots") {
                result = await this.orm.call("billo.inventory", "get_lots", [warehouseId], {
                    lot_filter: this.state.lotFilter,
                    query: this.state.query,
                    ...paging,
                });
            } else if (this.state.tab === "transfers") {
                result = await this.orm.call("billo.inventory", "get_transfers", [warehouseId], paging);
            } else if (this.state.tab === "documents") {
                result = await this.orm.call("billo.inventory", "get_documents", [warehouseId], {
                    kind: this.state.kind,
                    ...paging,
                });
            } else {
                result = await this.orm.call("billo.inventory", "get_adjustments", [warehouseId], paging);
            }
            if (seq !== this.seq) {
                return;
            }
            Object.assign(this.state, { records: result.records, total: result.total, status: "ready", error: "" });
        } catch (error) {
            if (seq === this.seq) {
                this.setError(error);
            }
        } finally {
            if (seq === this.seq) {
                this.state.busy = false;
            }
        }
    }

    reset() {
        this.state.offset = 0;
        this.state.records = [];
        this.load();
    }
    selectTab(tab) {
        if (this.state.tab !== tab) {
            this.state.tab = tab;
            this.reset();
        }
    }
    onSearch(query) {
        this.state.query = query;
        this.reset();
    }
    setLow(value) {
        if (this.state.onlyLow !== value) {
            this.state.onlyLow = value;
            this.reset();
        }
    }
    showLow() {
        this.state.onlyLow = true;
        if (this.state.tab !== "stock") {
            this.state.tab = "stock";
        }
        this.reset();
    }
    async loadSummary() {
        try {
            this.state.summary = await this.orm.call("billo.inventory", "get_summary", [this.billo.state.warehouseId]);
        } catch {
            this.state.summary = null; // optional cards: the lists still work
        }
    }
    onLotFilter(ev) {
        this.state.lotFilter = ev.target.value;
        this.reset();
    }
    onKindChange(ev) {
        this.state.kind = ev.target.value;
        this.reset();
    }
    onPage(offset) {
        this.state.offset = offset;
        this.load();
    }
    rowKey() {
        return this.state.tab === "stock" ? "product_id" : "id";
    }
    get rowClickHandler() {
        if (this.state.tab === "transfers") {
            return (row) => this.openTransfer(row);
        }
        return this.state.tab === "documents" ? (row) => this.openPicking(row) : undefined;
    }
    openTransfer(row) {
        this.dialog.add(TransferView, { transferId: row.id, onChange: () => this.load() });
    }
    newTransfer() {
        this.dialog.add(TransferDialog, {
            warehouse: this.warehouse,
            onDone: (transfer) => {
                this.state.tab = "transfers";
                this.reset();
                this.loadSummary();
                this.openTransfer(transfer);
            },
        });
    }
    openPicking(row) {
        this.dialog.add(StockDocumentView, { pickingId: row.id, title: row.name });
    }
    openDocument(mode) {
        this.dialog.add(StockDocumentDialog, {
            mode,
            warehouse: this.warehouse,
            onDone: () => {
                this.state.tab = mode === "receipt" ? "documents" : "stock";
                this.reset();
                this.loadSummary();
            },
        });
    }
}

billoPages.add("stock", { component: BilloStockPage, icon: "stock", group: "main", sequence: 30 });
