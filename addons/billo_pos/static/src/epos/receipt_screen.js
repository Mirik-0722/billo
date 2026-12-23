import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { _t } from "@web/core/l10n/translation";
import { billoOrderNumber, formatSom } from "./utils";

/** Billo ePOS after the payment: result, print, next sale. */
patch(ReceiptScreen.prototype, {
    formatSom(amount, withCurrency = true) {
        return formatSom(amount, withCurrency);
    },
    /** Fast food: the order number to tell the customer. */
    get billoOrderNumber() {
        if (this.pos.config.billo_mode !== "food" || this.currentOrder.isRefund) {
            return "";
        }
        return billoOrderNumber(this.currentOrder);
    },
    get billoNextLabel() {
        return this.pos.config.billo_mode === "food" ? _t("New order") : _t("New sale");
    },
    get billoOrderType() {
        return this.currentOrder.billo_order_type === "takeaway" ? _t("Take away") : _t("Here");
    },
    get billoPayments() {
        const byMethod = new Map();
        for (const p of this.currentOrder.payment_ids) {
            if (p.is_change) {
                continue;
            }
            const name = p.payment_method_id?.name || "";
            byMethod.set(name, (byMethod.get(name) || 0) + p.amount);
        }
        return [...byMethod.entries()].map(([name, amount]) => ({ name, amount }));
    },
    get billoChange() {
        return Math.abs(
            this.currentOrder.payment_ids.filter((p) => p.is_change).reduce((sum, p) => sum + p.amount, 0)
        );
    },
});
