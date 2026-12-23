import { useBilloLive } from "@billo_web/core/live";
import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { formatFloat, formatInteger } from "@web/views/fields/formatters";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage, formatMoney } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloKpiCard } from "@billo_web/components/kpi/billo_kpi_card";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloPager } from "@billo_web/components/pager/billo_pager";
import { BilloSearch } from "@billo_web/components/search/billo_search";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloTable } from "@billo_web/components/table/billo_table";
import { ProductFormDialog } from "./product_form_dialog";
import { ProductImportDialog } from "./product_import_dialog";
import { CategoriesDialog } from "./category_dialogs";

const PAGE_SIZE = 50;

export class BilloProductsPage extends Component {
    static template = "billo_product.ProductsPage";
    static components = { BilloIcon, BilloKpiCard, BilloPageHeader, BilloPager, BilloSearch, BilloState, BilloTable };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.billo = useService("billo");
        this.searchRef = useRef("search");
        this.state = useState({
            status: "loading", // loading | ready | error | forbidden | offline
            error: "",
            records: [],
            total: 0,
            offset: 0,
            query: "",
            categoryId: "",
            tab: "all", // all | low | archived
            exactId: false,
            options: null,
            summary: null,
            lowThreshold: 5,
            busy: false,
            exporting: false,
        });
        this.requestSeq = 0;
        // New products, prices and stock appear without reloading the page.
        useBilloLive(["products", "stock"], () => this.state.status === "ready" && this.reload());
        onWillStart(async () => {
            try {
                this.state.options = await this.orm.call("billo.catalog", "get_form_options", []);
            } catch (error) {
                this.setError(error);
                return;
            }
            await Promise.all([this.load(), this.loadSummary()]);
        });
    }

    // ------------------------------------------------------------------ data
    get warehouse() {
        return this.billo.warehouse;
    }
    get options() {
        return this.state.options || {};
    }
    get currencyId() {
        return this.options.currency?.id;
    }
    get summary() {
        return this.state.summary;
    }
    get kpis() {
        const k = this.state.summary;
        const qty = formatFloat(k.low_threshold, { digits: [16, 0] });
        return [
            { key: "products", label: _t("Products"), value: formatInteger(k.products), hint: _t("active catalog"),
              icon: "box", onClick: () => this.selectTab("all") },
            { key: "categories", label: _t("Categories"), value: formatInteger(k.categories), hint: _t("product groups"),
              icon: "tag", onClick: this.options.can_edit_categories ? () => this.openCategories() : undefined },
            { key: "low", label: _t("Low stock"), value: k.has_warehouse ? formatInteger(k.low) : "—",
              hint: _t("on hand ≤ %(qty)s pcs", { qty }), icon: "stock",
              onClick: k.has_warehouse ? () => this.selectTab("low") : undefined },
            { key: "mxik", label: _t("MXIK required"), value: formatInteger(k.without_mxik), hint: _t("not entered yet"),
              icon: "barcode" },
        ];
    }
    get tabs() {
        const tabs = [{ key: "all", label: _t("All") }];
        if (this.warehouse) {
            tabs.push({ key: "low", label: _t("Low stock") });
        }
        tabs.push({ key: "archived", label: _t("Archived") });
        return tabs;
    }
    get columns() {
        const columns = [
            { name: "name", label: _t("Product name"), slot: true },
            { name: "categ_name", label: _t("Category") },
            { name: "list_price", label: _t("Sale price"), slot: true },
        ];
        if (this.options.can_see_cost) {
            columns.push({
                name: "standard_price",
                label: _t("Cost"),
                class: "billo-num",
                format: (r) => formatMoney(r.standard_price, this.currencyId),
            });
        }
        if (this.warehouse) {
            columns.push({ name: "qty_available", label: _t("On hand"), slot: true });
        }
        columns.push({ name: "mxik", label: _t("MXIK"), slot: true });
        columns.push({ name: "actions", label: "", align: "end", slot: true });
        return columns;
    }
    get countLabel() {
        return _t("%(count)s products", { count: formatInteger(this.state.total) });
    }
    subline(row) {
        return [row.barcode, row.variant].filter(Boolean).join(" · ");
    }
    formatPrice(value) {
        return formatMoney(value, this.currencyId);
    }
    formatQty(row) {
        const whole = Math.abs(row.qty_available % 1) < 1e-9;
        const qty = formatFloat(row.qty_available, { digits: [16, whole ? 0 : 2] });
        return `${qty} ${row.uom_name}`;
    }
    qtyTone(row) {
        if (row.qty_available < 0) {
            return "danger";
        }
        return row.qty_available <= this.state.lowThreshold ? "warning" : "success";
    }
    get emptyMessage() {
        if (this.state.query) {
            return _t('No product matches "%(query)s".', { query: this.state.query });
        }
        if (this.state.tab === "low") {
            return _t("No product is running low.");
        }
        return this.state.tab === "archived"
            ? _t("There are no archived products.")
            : _t("Add the first product or import a list.");
    }
    get canCreateFromQuery() {
        return this.options.can_create && this.state.query && this.state.tab !== "archived";
    }

    setError(error) {
        const kind = errorKind(error);
        this.state.status = kind === "validation" ? "error" : kind;
        this.state.error = errorMessage(error);
    }

    async load() {
        const seq = ++this.requestSeq;
        this.state.busy = true;
        if (!this.state.records.length) {
            this.state.status = "loading";
        }
        try {
            const result = await this.orm.call("billo.catalog", "search_products", [], {
                ...this.searchParams,
                offset: this.state.offset,
                limit: PAGE_SIZE,
            });
            if (seq !== this.requestSeq) {
                return; // a newer search is in flight
            }
            Object.assign(this.state, {
                records: result.records,
                total: result.total,
                lowThreshold: result.low_threshold ?? this.state.lowThreshold,
                exactId: result.exact_id,
                status: "ready",
                error: "",
            });
        } catch (error) {
            if (seq === this.requestSeq) {
                this.setError(error);
            }
        } finally {
            if (seq === this.requestSeq) {
                this.state.busy = false;
            }
        }
    }

    get searchParams() {
        return {
            query: this.state.query,
            category_id: this.state.categoryId ? Number(this.state.categoryId) : false,
            archived: this.state.tab === "archived",
            only_low: this.state.tab === "low",
            warehouse_id: this.billo.state.warehouseId || false,
        };
    }
    async loadSummary() {
        try {
            this.state.summary = await this.orm.call("billo.catalog", "get_summary", [], {
                warehouse_id: this.billo.state.warehouseId || false,
            });
        } catch {
            this.state.summary = null; // the cards are optional: the list still works
        }
    }
    reload() {
        return Promise.all([this.load(), this.loadSummary()]);
    }

    // --------------------------------------------------------------- handlers
    onSearch(query) {
        this.state.query = query;
        this.state.offset = 0;
        this.load();
    }
    onCategoryChange(ev) {
        this.state.categoryId = ev.target.value;
        this.state.offset = 0;
        this.load();
    }
    selectTab(key) {
        if (this.state.tab === key) {
            return;
        }
        this.state.tab = key;
        this.state.offset = 0;
        this.load();
    }
    onPage(offset) {
        this.state.offset = offset;
        this.load();
    }
    isSelected(categoryId) {
        return String(categoryId) === String(this.state.categoryId);
    }
    get rowClickHandler() {
        return this.options.can_write ? (row) => this.openForm(row.id) : undefined;
    }
    archiveLabel(row) {
        return row.active ? _t("Archive") : _t("Restore");
    }
    rowClass(row) {
        if (row.id === this.state.exactId) {
            return "billo-table__row--highlight";
        }
        return row.active ? "" : "billo-table__row--muted";
    }

    openForm(productId = false, barcode = "") {
        this.dialog.add(ProductFormDialog, {
            productId,
            initialBarcode: barcode,
            options: this.options,
            onSaved: () => this.reload(),
        });
    }
    createFromQuery() {
        const looksLikeBarcode = /^[\x21-\x7e]+$/.test(this.state.query) && /\d/.test(this.state.query);
        this.openForm(false, looksLikeBarcode ? this.state.query : "");
    }
    openCategories() {
        this.dialog.add(CategoriesDialog, {
            onChanged: async () => {
                this.state.options = await this.orm.call("billo.catalog", "get_form_options", []);
                await this.reload();
            },
        });
    }
    openImport() {
        this.dialog.add(ProductImportDialog, {
            canSeeCost: Boolean(this.options.can_see_cost),
            onDone: () => this.reload(),
        });
    }
    async exportCsv() {
        if (this.state.exporting) {
            return;
        }
        this.state.exporting = true;
        try {
            const rows = [];
            for (let offset = 0; ; offset += 200) {
                const result = await this.orm.call("billo.catalog", "search_products", [], {
                    ...this.searchParams, offset, limit: 200,
                });
                rows.push(...result.records);
                if (!result.records.length || rows.length >= result.total) {
                    break;
                }
            }
            const header = [_t("Product name"), _t("Barcode"), _t("Category"), _t("Sale price"), _t("On hand"),
                _t("Unit"), _t("MXIK")];
            const quote = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
            const lines = [header, ...rows.map((r) => [r.display_name, r.barcode, r.categ_name, r.list_price,
                r.is_storable ? r.qty_available ?? "" : "", r.uom_name, r.mxik])];
            const content = lines.map((line) => line.map(quote).join(";")).join("\r\n");
            const blob = new Blob(["\ufeff" + content], { type: "text/csv;charset=utf-8" });
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = "billo-products.csv";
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
    confirmArchive(row) {
        const archive = row.active;
        this.dialog.add(ConfirmationDialog, {
            title: archive ? _t("Archive product") : _t("Restore product"),
            body: archive
                ? _t("%(name)s will be hidden from sales and search. You can restore it later.", {
                      name: row.display_name,
                  })
                : _t("%(name)s will be available for sale again.", { name: row.display_name }),
            confirmLabel: archive ? _t("Archive") : _t("Restore"),
            confirm: async () => {
                try {
                    await this.orm.call("billo.catalog", "set_active", [[row.id], !archive]);
                    this.notification.add(archive ? _t("Product archived.") : _t("Product restored."), {
                        type: "success",
                    });
                    await this.reload();
                } catch (error) {
                    this.notification.add(errorMessage(error), { type: "danger" });
                }
            },
            cancel: () => {},
        });
    }
}

billoPages.add("products", { component: BilloProductsPage, icon: "box", group: "main", sequence: 20 });
