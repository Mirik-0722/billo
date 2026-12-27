import { useEffect, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { formatQty, formatSom, paymentMethods } from "./utils";

/**
 * Billo ePOS payment (design "Windows ePOS — To‘lov"): cash, terminal
 * (card) or mixed. The payment lines are built from the chosen mode right
 * before Odoo's validation, so the order total and the payments always
 * match; Odoo's validation is locked against a double click.
 *
 * Until the bank terminal is connected (B09) the card part is confirmed by
 * the cashier after the terminal shows "approved": nothing is shown as paid
 * before that confirmation.
 */
patch(PaymentScreen.prototype, {
    setup() {
        super.setup();
        const { cash, card } = paymentMethods(this.pos);
        this.billoCash = cash;
        this.billoCard = card;
        this.billoForm = useState({ mode: cash ? "cash" : "card", received: "", cashPart: "", busy: false, error: "" });
        // the cashier types the cash at once, without clicking the field first
        useEffect(
            () => {
                document.querySelector(".billo-epos-pay__input")?.focus();
            },
            () => [this.billoForm.mode]
        );
    },
    formatSom(amount, withCurrency = true) {
        return formatSom(amount, withCurrency);
    },
    get billoDue() {
        return this.currentOrder.totalDue;
    },
    get billoIsRefund() {
        return this.billoDue < 0;
    },
    /** Part paid by other means (bonus points, B08); 0 here. */
    get billoBonusAmount() {
        return 0;
    },
    /** What is left for cash / terminal. */
    get billoToPay() {
        return this.billoDue - this.billoBonusAmount;
    },
    get billoItems() {
        const qty = this.currentOrder.lines
            .filter((l) => !l.combo_parent_id)
            .reduce((sum, l) => sum + Math.abs(l.getQuantity()), 0);
        return formatQty(qty);
    },
    get billoBranch() {
        return this.pos.config.company_id?.name || "";
    },
    billoSetMode(mode) {
        this.billoForm.mode = mode;
        this.billoForm.error = "";
    },
    billoNumber(value) {
        let text = String(value || "").replace(/[^\d.,]/g, "");
        // "200.000" and "1,200,000" are thousands, not 200 so‘m
        if (/^\d{1,3}([.,]\d{3})+$/.test(text)) {
            text = text.replace(/[.,]/g, "");
        }
        const n = Number(text.replace(",", "."));
        return Number.isFinite(n) ? n : 0;
    },
    /** Enter in the amount field completes the payment (when it can be completed). */
    billoOnPayKey(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.billoComplete();
        }
    },
    billoOnReceived(ev) {
        this.billoForm.received = ev.target.value;
    },
    billoOnCashPart(ev) {
        this.billoForm.cashPart = ev.target.value;
    },
    billoQuick(amount) {
        this.billoForm.received = String(amount);
    },
    /** Exact amount and the next round banknote sums. */
    get billoQuickAmounts() {
        const due = Math.ceil(this.billoToPay);
        const amounts = [due];
        for (const step of [10000, 50000, 100000, 200000]) {
            const up = Math.ceil(due / step) * step;
            if (up > due && !amounts.includes(up)) {
                amounts.push(up);
            }
        }
        return amounts.slice(0, 4);
    },
    get billoReceived() {
        return this.billoForm.received === "" ? this.billoToPay : this.billoNumber(this.billoForm.received);
    },
    get billoChange() {
        return Math.max(0, this.billoReceived - this.billoToPay);
    },
    get billoCashPart() {
        return Math.min(this.billoNumber(this.billoForm.cashPart), this.billoToPay);
    },
    get billoCardPart() {
        return Math.max(0, this.billoToPay - this.billoCashPart);
    },
    get billoCanPay() {
        if (this.currentOrder.isEmpty() || this.billoForm.busy) {
            return false;
        }
        const mode = this.billoForm.mode;
        if (this.billoIsRefund) {
            return Boolean(mode === "card" ? this.billoCard : this.billoCash);
        }
        if (mode === "cash") {
            return Boolean(this.billoCash) && this.billoReceived >= this.billoToPay;
        }
        if (mode === "card") {
            return Boolean(this.billoCard);
        }
        if (this.billoToPay <= 0) {
            return true;
        }
        return Boolean(this.billoCash && this.billoCard) && this.billoCashPart > 0 && this.billoCardPart > 0;
    },
    get billoActionLabel() {
        if (this.billoIsRefund) {
            return _t("Return the money");
        }
        return this.billoForm.mode === "cash" ? _t("Complete the payment") : _t("Terminal approved — complete");
    },
    /** Payment lines of the chosen mode (replacing any previous ones). */
    billoBuildPayments() {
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
        const due = this.billoToPay;
        const mode = this.billoForm.mode;
        this.billoExtraPayments(add);
        if (this.billoIsRefund) {
            add(mode === "card" ? this.billoCard : this.billoCash, due);
        } else if (mode === "cash") {
            add(this.billoCash, this.billoReceived);
        } else if (mode === "card") {
            add(this.billoCard, due);
        } else {
            add(this.billoCash, this.billoCashPart);
            add(this.billoCard, this.billoCardPart);
        }
    },
    /** The card part is confirmed by the cashier (no connected terminal, B09). */
    get billoManualCard() {
        return true;
    },
    /** Hook: payment lines added before cash / terminal (bonus, B08). */
    billoExtraPayments(add) {},
    async billoComplete() {
        if (!this.billoCanPay) {
            return;
        }
        this.billoForm.busy = true;
        this.billoForm.error = "";
        try {
            this.billoBuildPayments();
            this.numberBuffer.reset();
            await this.validateOrder(false);
        } catch (error) {
            this.billoForm.error = error?.message || _t("The payment could not be completed.");
        } finally {
            this.billoForm.busy = false;
        }
    },
    billoBack() {
        for (const line of [...this.currentOrder.payment_ids]) {
            this.currentOrder.removePaymentline(line);
        }
        this.pos.onClickBackButton();
    },
});
