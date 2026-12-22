import { onMounted, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";

function newOpId() {
    return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/**
 * Bank terminal at the payment screen (B09).
 *
 * With a terminal on the cash desk the card part is sent to it and the sale
 * is completed only after the bank approves. A lost answer leaves the
 * payment "unknown": the cashier asks the status, and no new charge can
 * start for the sale until it is known (the server refuses it as well).
 * Without a terminal, or offline, the cashier confirms the card part.
 */
patch(PaymentScreen.prototype, {
    setup() {
        super.setup();
        this.billoTerminal = useState({ info: null, busy: false, approved: null, unknown: null, error: "" });
        onMounted(() => this.billoLoadTerminal());
    },
    async billoLoadTerminal() {
        if (!this.billoCard || this.pos.data.network.offline) {
            return;
        }
        try {
            const info = await this.pos.data.call("billo.terminal.payment", "pos_terminal", [this.pos.config.id]);
            this.billoTerminal.info = info || null;
            if (!info) {
                return;
            }
            const kind = this.billoIsRefund ? "refund" : "sale";
            const states = await this.pos.data.call("billo.terminal.payment", "order_state",
                [this.pos.config.id, this.currentOrder.uuid]);
            for (const payment of states.filter((p) => p.kind === kind || kind === "sale")) {
                this.billoTerminalResult(payment);
            }
        } catch {
            this.billoTerminal.info = null;
        }
    },
    get billoTerminalActive() {
        return Boolean(this.billoTerminal.info) && !this.pos.data.network.offline;
    },
    get billoManualCard() {
        return !this.billoTerminalActive;
    },
    /** Amount the terminal must charge (or refund) for the chosen mode. */
    get billoTerminalAmount() {
        const mode = this.billoForm.mode;
        if (this.billoIsRefund) {
            return mode === "card" ? Math.abs(this.billoToPay) : 0;
        }
        if (mode === "card") {
            return Math.max(0, this.billoToPay);
        }
        return mode === "mixed" ? this.billoCardPart : 0;
    },
    get billoNeedsTerminal() {
        return this.billoTerminalActive && this.billoTerminalAmount > 0;
    },
    get billoCanPay() {
        if (this.billoNeedsTerminal && (this.billoTerminal.unknown || this.billoTerminal.busy)) {
            return false;
        }
        return super.billoCanPay;
    },
    get billoActionLabel() {
        if (this.billoNeedsTerminal && !this.billoTerminalApprovedFor(this.billoTerminalAmount)) {
            return this.billoIsRefund ? _t("Refund to the card") : _t("Send to the terminal");
        }
        if (this.billoNeedsTerminal) {
            return _t("Complete the payment");
        }
        return super.billoActionLabel;
    },
    billoTerminalApprovedFor(amount) {
        const approved = this.billoTerminal.approved;
        return Boolean(approved) && Math.abs(approved.amount - amount) < 0.01;
    },
    billoSetMode(mode) {
        super.billoSetMode(mode);
        this.billoTerminal.error = "";
    },
    /** Store an answer of the server; returns true when approved. */
    billoTerminalResult(info) {
        this.billoTerminal.error = "";
        if (info.state === "approved") {
            this.billoTerminal.approved = info;
            this.billoTerminal.unknown = null;
            return true;
        }
        if (info.state === "declined") {
            this.billoTerminal.unknown = null;
            this.billoTerminal.error = _t("The bank declined the payment: %s. Choose another way to pay.", info.message || "-");
            return false;
        }
        this.billoTerminal.unknown = info;
        return false;
    },
    async billoTerminalSend() {
        const amount = this.billoTerminalAmount;
        if (this.billoTerminalApprovedFor(amount)) {
            return true;
        }
        if (this.billoTerminal.approved) {
            this.billoTerminal.error = _t(
                "The terminal has already approved %s for this sale. Set the terminal part to this amount.",
                this.formatSom(this.billoTerminal.approved.amount),
            );
            if (this.billoForm.mode === "mixed") {
                this.billoForm.cashPart = String(this.billoToPay - this.billoTerminal.approved.amount);
            }
            return false;
        }
        const opId = newOpId();
        this.billoTerminal.busy = true;
        this.billoTerminal.error = "";
        try {
            let info;
            if (this.billoIsRefund) {
                const origin = this.currentOrder.lines.find((l) => l.refunded_orderline_id)?.refunded_orderline_id?.order_id;
                info = await this.pos.data.call("billo.terminal.payment", "refund", [
                    this.pos.config.id, this.currentOrder.uuid, origin?.uuid || "", amount, opId,
                ]);
            } else {
                info = await this.pos.data.call("billo.terminal.payment", "pay", [
                    this.pos.config.id, this.currentOrder.uuid, amount, opId,
                ]);
            }
            if (info.blocked) {
                this.billoTerminalResult(info);
                this.billoTerminal.error = _t("An earlier terminal payment of this sale is not finished: check its status first.");
                return false;
            }
            return this.billoTerminalResult(info) && this.billoTerminalApprovedFor(amount)
                ? true
                : (info.state === "approved" ? this.billoTerminalSend() : false);
        } catch (error) {
            if (error?.data?.message || error?.message?.data) {
                this.billoTerminal.error = error.data?.message || error.message.data.message;
                return false;
            }
            // The answer was lost: the result is unknown until the status is asked.
            this.billoTerminal.unknown = { op_id: opId, state: "unknown", amount, message: "" };
            return false;
        } finally {
            this.billoTerminal.busy = false;
        }
    },
    async billoTerminalCheck() {
        const unknown = this.billoTerminal.unknown;
        if (!unknown || this.billoTerminal.busy) {
            return;
        }
        this.billoTerminal.busy = true;
        try {
            const info = await this.pos.data.call("billo.terminal.payment", "check_status", [unknown.op_id]);
            if (this.billoTerminalResult(info) && this.billoTerminalApprovedFor(this.billoTerminalAmount)) {
                await this.billoComplete();
            }
        } catch (error) {
            const message = error?.data?.message || "";
            if (message && unknown.state === "unknown" && !unknown.terminal) {
                // The request never reached the server: nothing was charged.
                this.billoTerminal.unknown = null;
                this.billoTerminal.error = _t("The payment did not reach the terminal. Send it again.");
            } else {
                this.billoTerminal.error = message || _t("No connection to the server. Try again.");
            }
        } finally {
            this.billoTerminal.busy = false;
        }
    },
    async billoComplete() {
        if (!this.billoNeedsTerminal) {
            return super.billoComplete();
        }
        if (!this.billoCanPay) {
            return;
        }
        if (await this.billoTerminalSend()) {
            return super.billoComplete();
        }
    },
    billoBuildPayments() {
        super.billoBuildPayments();
        const approved = this.billoTerminal.approved;
        if (!approved || !this.billoNeedsTerminal) {
            return;
        }
        const line = this.currentOrder.payment_ids.find((l) => l.payment_method_id?.id === this.billoCard.id);
        line?.update({
            transaction_id: approved.provider_tx_id || approved.op_id,
            payment_ref_no: approved.rrn || "",
            payment_method_authcode: approved.auth_code || "",
            card_no: (approved.card_mask || "").slice(-4),
            payment_status: "done",
        });
    },
});
