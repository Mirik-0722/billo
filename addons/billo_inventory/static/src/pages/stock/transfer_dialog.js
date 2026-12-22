import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, newRequestKey } from "@billo_web/core/utils";
import { BilloSearch } from "@billo_web/components/search/billo_search";

/** New transfer from the active warehouse to another branch. */
export class TransferDialog extends Component {
    static template = "billo_inventory.TransferDialog";
    static components = { Dialog, BilloSearch };
    static props = { close: Function, warehouse: Object, onDone: { type: Function, optional: true } };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.searchRef = useRef("picker");
        this.state = useState({
            targets: [],
            dest: "",
            lines: [],
            results: [],
            query: "",
            searching: false,
            note: "",
            saving: false,
            error: "",
        });
        this.requestKey = newRequestKey();
        this.searchSeq = 0;
        onWillStart(async () => {
            try {
                this.state.targets = await this.orm.call("billo.inventory", "get_transfer_targets", [
                    this.props.warehouse.id,
                ]);
            } catch (error) {
                this.state.error = errorMessage(error);
            }
        });
    }

    get target() {
        return this.state.targets.find((t) => String(t.id) === String(this.state.dest));
    }
    get canSubmit() {
        return Boolean(this.state.dest) && this.state.lines.length > 0 && !this.state.saving;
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
            const result = await this.orm.call("billo.catalog", "search_products", [], { query, limit: 8 });
            if (seq !== this.searchSeq) {
                return;
            }
            const exact = result.records.find((r) => r.id === result.exact_id);
            if (exact) {
                this.addProduct(exact);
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
        const line = this.state.lines.find((l) => l.product_id === product.id);
        if (line) {
            line.qty = String(Number(line.qty || 0) + 1);
        } else {
            this.state.lines.push({
                product_id: product.id,
                name: product.display_name,
                barcode: product.barcode,
                uom: product.uom_name,
                qty: "1",
            });
        }
        this.state.results = [];
    }
    removeLine(line) {
        this.state.lines = this.state.lines.filter((l) => l !== line);
    }

    async submit() {
        if (!this.canSubmit) {
            return;
        }
        for (const line of this.state.lines) {
            if (!(Number(line.qty) > 0)) {
                this.state.error = _t("Enter a quantity greater than zero for %(product)s.", { product: line.name });
                return;
            }
        }
        this.state.saving = true;
        this.state.error = "";
        try {
            const result = await this.orm.call("billo.inventory", "create_transfer", [], {
                warehouse_id: this.props.warehouse.id,
                dest_warehouse_id: Number(this.state.dest),
                lines: this.state.lines.map((l) => ({ product_id: l.product_id, qty: Number(l.qty) })),
                note: this.state.note,
                request_key: this.requestKey,
            });
            this.notification.add(
                result.state === "to_approve"
                    ? _t("%(document)s created: it waits for the accountant.", { document: result.name })
                    : _t("%(document)s created: ship it when the goods leave.", { document: result.name }),
                { type: "success" }
            );
            this.props.onDone?.(result);
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.saving = false;
        }
    }
}
