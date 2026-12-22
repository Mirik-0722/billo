import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { formatFloat } from "@web/views/fields/formatters";
import { errorKind, errorMessage, newRequestKey } from "@billo_web/core/utils";
import { BilloState } from "@billo_web/components/state/billo_state";

export const TRANSFER_TONE = { to_approve: "warning", approved: "primary", shipped: "primary", done: "success", cancel: "danger" };
const qty = (value) => formatFloat(value, { digits: [16, 3], trailingZeros: false });

/** One transfer: approve (accountant), ship (source), receive (destination). */
export class TransferView extends Component {
    static template = "billo_inventory.TransferView";
    static components = { Dialog, BilloState };
    static props = { transferId: Number, close: Function, onChange: { type: Function, optional: true } };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({ status: "loading", error: "", actionError: "", doc: null, receive: {}, close: false, busy: false });
        this.receiveKey = newRequestKey();
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.setDoc(await this.orm.call("billo.inventory", "get_transfer", [this.props.transferId]));
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        }
    }
    setDoc(doc) {
        this.state.doc = doc;
        this.state.receive = Object.fromEntries(doc.lines.map((l) => [l.id, String(l.in_transit)]));
    }
    get tone() {
        return TRANSFER_TONE[this.state.doc?.state] || "";
    }
    qty(value) {
        return qty(value);
    }
    date(value) {
        return value ? formatDateTime(deserializeDateTime(value)) : "";
    }
    toggleClose(ev) {
        this.state.close = ev.target.checked;
    }
    async run(method, kwargs = {}, message = "") {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.actionError = "";
        try {
            const doc = await this.orm.call("billo.inventory", method, [this.props.transferId], kwargs);
            this.setDoc(doc);
            if (message) {
                this.notification.add(message, { type: "success" });
            }
            this.props.onChange?.();
        } catch (error) {
            this.state.actionError = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    approve() {
        return this.run("approve_transfer", {}, _t("Transfer approved."));
    }
    ship() {
        return this.run("ship_transfer", {}, _t("Shipped: the goods are in transit."));
    }
    cancel() {
        return this.run("cancel_transfer", {}, _t("Transfer cancelled."));
    }
    async receive() {
        const lines = this.state.doc.lines.map((l) => ({ line_id: l.id, qty: Number(this.state.receive[l.id] || 0) }));
        await this.run("receive_transfer", { lines, close: this.state.close, request_key: this.receiveKey },
            _t("Received: the stock is updated."));
        this.receiveKey = newRequestKey();
    }
}
