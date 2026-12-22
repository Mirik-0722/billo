import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { formatFloat } from "@web/views/fields/formatters";
import { errorKind, errorMessage } from "@billo_web/core/utils";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloTable } from "@billo_web/components/table/billo_table";

const STATE_TONE = { done: "success", cancel: "danger", assigned: "primary", waiting: "warning", confirmed: "warning" };
const qty = (value) => formatFloat(value, { digits: [16, 3], trailingZeros: false });

/** Read-only view of a stock document (receipt, delivery, transfer) inside Billo. */
export class StockDocumentView extends Component {
    static template = "billo_inventory.StockDocumentView";
    static components = { Dialog, BilloState, BilloTable };
    static props = { pickingId: Number, title: { type: String, optional: true }, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ status: "loading", error: "", doc: null });
        onWillStart(() => this.load());
    }
    async load() {
        this.state.status = "loading";
        try {
            this.state.doc = await this.orm.call("billo.inventory", "get_document", [this.props.pickingId]);
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        }
    }
    get title() {
        return this.state.doc?.name || this.props.title || _t("Document");
    }
    get tone() {
        return STATE_TONE[this.state.doc?.state] || "";
    }
    date(value) {
        return value ? formatDateTime(deserializeDateTime(value)) : "";
    }
    get columns() {
        return [
            { name: "product", label: _t("Product") },
            { name: "barcode", label: _t("Barcode"), class: "billo-num text-muted" },
            { name: "demand", label: _t("Planned"), align: "end", class: "billo-num", format: (l) => `${qty(l.demand)} ${l.uom}` },
            { name: "quantity", label: _t("Done"), align: "end", class: "billo-num fw-semibold", format: (l) => `${qty(l.quantity)} ${l.uom}` },
        ];
    }
}
