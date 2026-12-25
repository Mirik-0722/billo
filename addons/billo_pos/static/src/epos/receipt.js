import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";
import { billoOrderNumber, formatQty, formatSom } from "./utils";

/**
 * Billo receipt (design "Chek dizayni"), 58 or 80 mm by the branch setting:
 * shop, branch, date · cash desk · number, cashier, customer, lines with
 * quantity and discount, total, payments, change, bonus, fiscal status,
 * footer. A reprint renders the same order: no new sale, no new fiscal
 * document.
 */
patch(OrderReceipt.prototype, {
    get billoCompany() {
        return this.order.company || {};
    },
    get billoWidthClass() {
        return this.billoCompany.billo_receipt_width === "58" ? "billo-receipt--58" : "billo-receipt--80";
    },
    get billoShop() {
        return this.billoCompany.billo_receipt_shop || this.billoCompany.name || "";
    },
    get billoBranchLine() {
        const c = this.billoCompany;
        return c.billo_receipt_branch_line || [c.city, c.street].filter(Boolean).join(", ");
    },
    get billoDate() {
        const value = this.order.date_order;
        let date = value;
        if (!value) {
            date = luxon.DateTime.now();
        } else if (typeof value === "string") {
            date = luxon.DateTime.fromSQL(value, { zone: "utc" }).toLocal();
        } else if (value.toLocal) {
            date = value.toLocal();
        }
        return date?.isValid ? date.toFormat("dd.MM.yyyy HH:mm") : "";
    },
    get billoNumber() {
        return this.order.pos_reference || this.order.name || "";
    },
    /** Fast food: the number called out when the order is ready. */
    get billoOrderNumber() {
        if (this.order.config?.billo_mode !== "food") {
            return "";
        }
        return billoOrderNumber(this.order);
    },
    get billoOrderType() {
        if (this.order.config?.billo_mode !== "food") {
            return "";
        }
        return this.order.billo_order_type === "takeaway" ? _t("Take away") : _t("Here");
    },
    get billoCashier() {
        return this.order.user_id?.name || this.order.getCashierName?.() || "";
    },
    get billoLines() {
        return (this.order.lines || [])
            .filter((line) => !line.combo_parent_id)
            .map((line) => ({
                key: line.uuid,
                name: line.full_product_name || line.getFullProductName(),
                qty: line.getQuantity(),
                qtyLabel: formatQty(line.getQuantity()),
                // price per unit before the line discount
                unit: formatSom(line.getQuantity() && line.discount < 100
                    ? line.displayPrice / line.getQuantity() / (1 - (line.discount || 0) / 100) : 0, false),
                total: formatSom(line.displayPrice, false),
                discount: line.discount || 0,
                note: line.customer_note || "",
            }));
    },
    get billoTotal() {
        return formatSom(this.order.priceIncl, false);
    },
    get billoPayments() {
        return this.paymentLines.map((p) => ({ name: p.payment_method_id?.name || "", amount: formatSom(p.amount, false) }));
    },
    get billoChange() {
        const change = Math.abs(this.order.payment_ids.filter((p) => p.is_change).reduce((s, p) => s + p.amount, 0));
        return change ? formatSom(change, false) : "";
    },
    get billoFooter() {
        return this.billoCompany.billo_receipt_footer || _t("Thank you for your purchase!");
    },
    /** Bonus of the sale (B08 fills ``billoBonusEarned`` on the order). */
    get billoBonus() {
        if (!this.billoCompany.billo_receipt_show_bonus) {
            return "";
        }
        const earned = this.order.billo_bonus_earned || this.order.billoBonusEarned || 0;
        const spent = this.order.billo_bonus_spent || this.order.billoBonusSpent || 0;
        return { earned: earned ? `+${formatSom(earned, false)}` : "", spent: spent ? `−${formatSom(spent, false)}` : "" };
    },
    /** Fiscal fields arrive with B10; until then the receipt says it is not fiscal. */
    get billoFiscal() {
        return this.order.billoFiscal || null;
    },
});
