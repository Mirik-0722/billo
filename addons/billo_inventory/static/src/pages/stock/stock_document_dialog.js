import { Component, useRef, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, newRequestKey } from "@billo_web/core/utils";
import { BilloSearch } from "@billo_web/components/search/billo_search";

/**
 * Receipt or opening balance for the active warehouse.
 *
 * mode "receipt": a receipt document (stock.picking) is created and validated.
 * mode "initial": an inventory adjustment for products without stock history.
 */
export class StockDocumentDialog extends Component {
    static template = "billo_inventory.StockDocumentDialog";
    static components = { Dialog, BilloSearch };
    static props = {
        close: Function,
        mode: { type: String, validate: (m) => ["receipt", "initial"].includes(m) },
        warehouse: Object,
        onDone: { type: Function, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.searchRef = useRef("picker");
        this.state = useState({
            lines: [], // {key, product_id, name, barcode, uom, qty, lots, expiry, lot_name, expiration_date}
            results: [],
            searching: false,
            query: "",
            partners: [],
            partnerQuery: "",
            partner: null,
            note: "",
            saving: false,
            error: "",
        });
        // One key per dialog: retrying the same submission is idempotent.
        this.requestKey = newRequestKey();
        this.searchSeq = 0;
        this.lineSeq = 0;
    }
    addLot(line) {
        const index = this.state.lines.indexOf(line);
        this.state.lines.splice(index + 1, 0, { ...line, key: ++this.lineSeq, qty: "1", lot_name: "", expiration_date: "" });
    }

    get title() {
        return this.props.mode === "receipt" ? _t("New receipt") : _t("Opening balance");
    }
    get submitLabel() {
        return this.props.mode === "receipt" ? _t("Validate receipt") : _t("Apply opening balance");
    }
    get canSubmit() {
        return this.state.lines.length > 0 && !this.state.saving;
    }

    async onSearch(query) {
        this.state.query = query;
        const seq = ++this.searchSeq;
        if (!query) {
            this.state.results = [];
            return;
        }
        this.state.searching = true;
        try {
            const result = await this.orm.call("billo.catalog", "search_products", [], {
                query,
                limit: 8,
            });
            if (seq !== this.searchSeq) {
                return;
            }
            const exact = result.records.find((r) => r.id === result.exact_id);
            if (exact) {
                // Scanned barcode: add immediately and keep scanning.
                this.addProduct(exact);
                this.state.results = [];
                this.searchRef.el?.querySelector("input")?.select();
            } else {
                this.state.results = result.records;
            }
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            if (seq === this.searchSeq) {
                this.state.searching = false;
            }
        }
    }

    addProduct(product) {
        if (!product.is_storable) {
            this.state.error = _t("%(product)s is not tracked in stock.", { product: product.display_name });
            return;
        }
        this.state.error = "";
        // a product with lots gets one line per lot: a new scan adds to the line still without a lot
        const line = this.state.lines.find(
            (l) => l.product_id === product.id && (!l.lots || !l.lot_name)
        );
        if (line) {
            line.qty = String(Number(line.qty || 0) + 1);
        } else {
            this.state.lines.push({
                key: ++this.lineSeq,
                product_id: product.id,
                name: product.display_name,
                barcode: product.barcode,
                uom: product.uom_name,
                qty: "1",
                lots: Boolean(product.track_lots),
                expiry: Boolean(product.use_expiration_date),
                lot_name: "",
                expiration_date: "",
            });
        }
        this.state.results = [];
    }
    removeLine(line) {
        this.state.lines = this.state.lines.filter((l) => l !== line);
    }

    async searchPartners(ev) {
        const query = ev.target.value;
        this.state.partnerQuery = query;
        this.state.partner = null;
        if (query.trim().length < 2) {
            this.state.partners = [];
            return;
        }
        try {
            const result = await this.orm.call("res.partner", "name_search", [], {
                name: query.trim(),
                limit: 8,
            });
            if (this.state.partnerQuery === query) {
                this.state.partners = result.map(([id, name]) => ({ id, name }));
            }
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
    selectPartner(partner) {
        this.state.partner = partner;
        this.state.partnerQuery = partner.name;
        this.state.partners = [];
    }

    validate() {
        if (!this.state.lines.length) {
            return _t("Add at least one product.");
        }
        for (const line of this.state.lines) {
            const value = Number(line.qty);
            if (!line.qty || isNaN(value) || value <= 0) {
                return _t("Enter a quantity greater than zero for %(product)s.", { product: line.name });
            }
            if (line.lots && !line.lot_name.trim()) {
                return _t("Enter the lot number of %(product)s.", { product: line.name });
            }
            if (line.lots && line.expiry && !line.expiration_date) {
                return _t("Enter the expiry date of %(product)s, lot %(lot)s.", {
                    product: line.name,
                    lot: line.lot_name,
                });
            }
        }
        return "";
    }

    async submit() {
        if (this.state.saving) {
            return;
        }
        this.state.error = this.validate();
        if (this.state.error) {
            return;
        }
        this.state.saving = true;
        const lines = this.state.lines.map((l) => ({
            product_id: l.product_id,
            qty: Number(l.qty),
            lot_name: l.lots ? l.lot_name.trim() : "",
            expiration_date: l.lots && l.expiry ? l.expiration_date : false,
        }));
        try {
            if (this.props.mode === "receipt") {
                const result = await this.orm.call("billo.inventory", "create_receipt", [], {
                    warehouse_id: this.props.warehouse.id,
                    lines,
                    partner_id: this.state.partner?.id || false,
                    note: this.state.note,
                    request_key: this.requestKey,
                });
                const message = result.needs_lots
                    ? _t("%(document)s created. Lots / serial numbers are required: finish it in Inventory.", {
                          document: result.name,
                      })
                    : _t("%(document)s validated: stock updated.", { document: result.name });
                this.notification.add(message, { type: result.needs_lots ? "warning" : "success" });
            } else {
                await this.orm.call("billo.inventory", "set_initial_stock", [], {
                    warehouse_id: this.props.warehouse.id,
                    lines,
                    reason: this.state.note,
                    request_key: this.requestKey,
                });
                this.notification.add(_t("Opening balance applied."), { type: "success" });
            }
            this.props.onDone?.();
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.saving = false;
        }
    }
}
