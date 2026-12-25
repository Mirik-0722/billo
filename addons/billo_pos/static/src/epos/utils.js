import { _t } from "@web/core/l10n/translation";

/** "163 500 so‘m": whole so‘m, thin groups, no decimals (design). */
export function formatSom(amount, withCurrency = true) {
    const value = Math.round(Number(amount) || 0);
    const sign = value < 0 ? "−" : "";
    const digits = String(Math.abs(value)).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");
    return withCurrency ? `${sign}${digits}\u00a0${_t("so‘m")}` : `${sign}${digits}`;
}

/** Quantity without useless decimals: 84, 1.5 */
export function formatQty(qty) {
    const value = Number(qty) || 0;
    return Number.isInteger(value) ? String(value) : String(Math.round(value * 1000) / 1000);
}

// Icon backgrounds of the product cards (design: categories).
const PALETTE = ["#CEF6DF", "#DCEAFF", "#FFECBB", "#FEE2CB", "#EADCFD", "#CDF1F4"];

export function categoryColor(categoryId) {
    if (!categoryId) {
        return PALETTE[0];
    }
    return PALETTE[categoryId % PALETTE.length];
}

/** Cash payment method and the card (bank) method of the cash desk. */
export function paymentMethods(pos) {
    const methods = pos.config.payment_method_ids || [];
    const cash = methods.find((m) => m.is_cash_count);
    // bonus points (billo_loyalty) are not a card
    // … and neither are Click, Payme and the like (billo_pay)
    const card = methods.find(
        (m) => !m.is_cash_count && m.type !== "pay_later" && !m.billo_is_bonus && !m.billo_pay_provider
    );
    return { cash, card };
}

/**
 * Fast food: the short number called out when the order is ready. The last
 * three digits of the order counter of the cash desk (the full reference
 * stays on the receipt).
 */
export function billoOrderNumber(order) {
    return String(order?.tracking_number || "").slice(-3).padStart(3, "0");
}
