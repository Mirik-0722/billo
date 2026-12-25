import { onMounted, useRef, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";

const CODE_MIN = 6;

function newOpId() {
    return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function serverMessage(error) {
    return error?.data?.message || error?.message?.data?.message || "";
}

/**
 * Click, Payme and other providers at the payment screen (B09).
 *
 * The providers of the cash desk come from the server; each gets a button
 * under Cash / Terminal / Mixed. The customer opens the payment code in the
 * app, the cashier scans it (the scanner types it into the field and
 * presses Enter), the amount is charged and the sale is completed only
 * after the provider approves. A lost answer leaves the payment "unknown":
 * no other way to pay can be chosen and nothing is charged again until the
 * status is known (the server refuses it as well).
 */
patch(PaymentScreen.prototype, {
    setup() {
        super.setup();
        this.billoPay = useState({
            providers: [], refundWith: null, code: "", busy: false, approved: null, unknown: null, error: "",
        });
        this.billoPayCode = useRef("billoPayCode");
        onMounted(() => this.billoLoadPay());
    },
    billoPayMethod(code) {
        return (this.pos.config.payment_method_ids || []).find((m) => m.billo_pay_provider === code);
    },
    get billoPayOrigin() {
        return this.currentOrder.lines.find((l) => l.refunded_orderline_id)?.refunded_orderline_id?.order_id;
    },
    async billoLoadPay() {
        if (this.pos.data.network.offline) {
            return;
        }
        try {
            const config = this.pos.config.id;
            const providers = await this.pos.data.call("billo.pay.payment", "pos_providers", [config]);
            // a provider switched on during the open day appears after "Reload"
            this.billoPay.providers = providers.filter((p) => this.billoPayMethod(p.code));
            if (!this.billoPay.providers.length) {
                return;
            }
            if (this.billoIsRefund) {
                const origin = this.billoPayOrigin;
                this.billoPay.refundWith = origin
                    ? await this.pos.data.call("billo.pay.payment", "paid_with", [config, origin.uuid])
                    : null;
                return;
            }
            const states = await this.pos.data.call("billo.pay.payment", "order_state", [config, this.currentOrder.uuid]);
            for (const info of states) {
                this.billoPayResult(info);
            }
        } catch {
            this.billoPay.providers = [];
        }
    },
    /** Provider buttons to show. A return goes back the way the sale was paid. */
    get billoPayModes() {
        if (this.pos.data.network.offline) {
            return [];
        }
        if (this.billoIsRefund) {
            return this.billoPay.providers.filter((p) => p.refund && p.code === this.billoPay.refundWith);
        }
        return this.billoPay.providers;
    },
    get billoPayProvider() {
        const mode = this.billoForm.mode || "";
        return mode.startsWith("pay:") ? this.billoPay.providers.find((p) => p.code === mode.slice(4)) || null : null;
    },
    get billoPayTitle() {
        // "Click · 140 000 so‘m": the provider and what it charges (or gives back)
        const held = this.billoPay.unknown || this.billoPay.approved;
        const label = held?.provider_label || this.billoPayProvider?.label || "";
        return `${label} · ${this.formatSom(held ? held.amount : this.billoPayAmount)}`;
    },
    get billoPayAmount() {
        return Math.abs(this.billoToPay);
    },
    billoPayApprovedFor(amount) {
        const approved = this.billoPay.approved;
        return Boolean(approved) && Math.abs(approved.amount - amount) < 0.01;
    },
    get billoCanPay() {
        const provider = this.billoPayProvider;
        if (!provider || this.billoPayAmount <= 0) {
            return super.billoCanPay;
        }
        if (this.currentOrder.isEmpty() || this.billoForm.busy || this.billoPay.busy || this.billoPay.unknown) {
            return false;
        }
        if (this.billoPay.approved) {
            return this.billoPayApprovedFor(this.billoPayAmount);
        }
        return this.billoIsRefund || this.billoPay.code.trim().length >= CODE_MIN;
    },
    get billoActionLabel() {
        const provider = this.billoPayProvider;
        if (!provider || this.billoPayAmount <= 0) {
            return super.billoActionLabel;
        }
        if (this.billoPayApprovedFor(this.billoPayAmount)) {
            return _t("Complete the payment");
        }
        return this.billoIsRefund ? _t("Refund through %s", provider.label) : _t("Charge through %s", provider.label);
    },
    billoSetMode(mode) {
        // Money was taken (or may have been) through a provider: the way to pay stays.
        const held = this.billoPay.approved || this.billoPay.unknown;
        if (held && mode !== `pay:${held.provider}`) {
            this.billoPay.error = _t("%s already has a payment of this sale. Complete it or check its status first.", held.provider_label);
            return;
        }
        super.billoSetMode(mode);
        this.billoPay.error = "";
        if (mode.startsWith("pay:")) {
            this.billoPayFocus();
        }
    },
    billoPayFocus() {
        setTimeout(() => this.billoPayCode.el?.focus(), 50);
    },
    billoOnPayCode(ev) {
        this.billoPay.code = ev.target.value;
    },
    billoOnPayKey(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.billoPay.code = ev.target.value;
            this.billoComplete();
        }
    },
    /** Store an answer of the server; returns true when approved. */
    billoPayResult(info) {
        this.billoPay.error = "";
        if (info.state === "approved") {
            this.billoPay.approved = info;
            this.billoPay.unknown = null;
            this.billoForm.mode = `pay:${info.provider}`;
            return true;
        }
        if (info.state === "declined") {
            this.billoPay.unknown = null;
            this.billoPay.error = _t("%(provider)s declined the payment: %(reason)s. Scan a new code or choose another way to pay.", {
                provider: info.provider_label,
                reason: info.message || "-",
            });
            return false;
        }
        this.billoPay.unknown = info;
        this.billoForm.mode = `pay:${info.provider}`;
        return false;
    },
    async billoPaySend() {
        const provider = this.billoPayProvider;
        const amount = this.billoPayAmount;
        if (this.billoPayApprovedFor(amount)) {
            return true;
        }
        const opId = newOpId();
        const code = this.billoPay.code.trim();
        this.billoPay.busy = true;
        this.billoPay.error = "";
        try {
            let info;
            if (this.billoIsRefund) {
                info = await this.pos.data.call("billo.pay.payment", "refund", [
                    this.pos.config.id, this.currentOrder.uuid, this.billoPayOrigin?.uuid || "", amount, opId,
                ]);
            } else {
                info = await this.pos.data.call("billo.pay.payment", "pay", [
                    this.pos.config.id, this.currentOrder.uuid, amount, opId, provider.code, code,
                ]);
            }
            this.billoPay.code = ""; // a payment code works once
            if (info.blocked) {
                this.billoPayResult(info);
                this.billoPay.error = _t("An earlier payment of this sale is not finished: check its status first.");
                return false;
            }
            if (!this.billoPayResult(info)) {
                return false;
            }
            if (!this.billoPayApprovedFor(amount)) {
                this.billoPay.error = _t("%(provider)s has already approved %(amount)s for this sale: the amount to pay must be the same.", {
                    provider: info.provider_label,
                    amount: this.formatSom(info.amount),
                });
                return false;
            }
            return true;
        } catch (error) {
            const message = serverMessage(error);
            if (message) {
                this.billoPay.error = message;
                return false;
            }
            // The answer was lost: the result is unknown until the status is asked.
            this.billoPay.unknown = {
                op_id: opId, state: "unknown", amount, provider: provider.code, provider_label: provider.label, lost: true,
            };
            return false;
        } finally {
            this.billoPay.busy = false;
            if (!this.billoPay.approved && !this.billoPay.unknown) {
                this.billoPayFocus();
            }
        }
    },
    async billoPayCheck() {
        const unknown = this.billoPay.unknown;
        if (!unknown || this.billoPay.busy) {
            return;
        }
        this.billoPay.busy = true;
        try {
            const info = await this.pos.data.call("billo.pay.payment", "check_status", [unknown.op_id]);
            if (this.billoPayResult(info) && this.billoPayApprovedFor(this.billoPayAmount)) {
                this.billoPay.busy = false;
                await this.billoComplete();
            }
        } catch (error) {
            const message = serverMessage(error);
            if (message && unknown.lost) {
                // The request never reached the server: nothing was charged.
                this.billoPay.unknown = null;
                this.billoPay.error = _t("The payment did not reach the provider. Scan the code again.");
                this.billoPayFocus();
            } else {
                this.billoPay.error = message || _t("No connection to the server. Try again.");
            }
        } finally {
            this.billoPay.busy = false;
        }
    },
    async billoComplete() {
        if (!this.billoPayProvider || this.billoPayAmount <= 0) {
            return super.billoComplete();
        }
        if (!this.billoCanPay) {
            return;
        }
        if (await this.billoPaySend()) {
            return super.billoComplete();
        }
    },
    billoBuildPayments() {
        const provider = this.billoPayProvider;
        if (!provider) {
            return super.billoBuildPayments();
        }
        const order = this.currentOrder;
        for (const line of [...order.payment_ids]) {
            order.removePaymentline(line);
        }
        const add = (method, amount) => {
            if (!amount) {
                return;
            }
            const result = order.addPaymentline(method);
            if (!result.status) {
                throw new Error(result.data);
            }
            result.data.setAmount(amount);
        };
        const method = this.billoPayMethod(provider.code);
        this.billoExtraPayments(add);
        add(method, this.billoToPay);
        const approved = this.billoPay.approved;
        const line = order.payment_ids.find((l) => l.payment_method_id?.id === method.id);
        if (approved && line) {
            line.update({ transaction_id: approved.provider_tx_id || approved.op_id, payment_status: "done" });
        }
    },
});
