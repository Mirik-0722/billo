import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";
import { formatSom } from "./utils";

/** Billo ePOS after the payment: result, print, next sale. */
patch(ReceiptScreen.prototype, {
    formatSom(amount, withCurrency = true) {
        return formatSom(amount, withCurrency);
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
