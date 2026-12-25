import { registry } from "@web/core/registry";
import { formatSom } from "./utils";

/**
 * Money in the Odoo parts of the cash desk (closing the day, cash in / out,
 * the receipts list) is written as everywhere in Billo: "812 000 so‘m",
 * whole so‘m, no ".00". Other currencies keep the Odoo format.
 */
export const billoSomService = {
    dependencies: ["pos", "contextual_utils_service"],
    start(env, { pos }) {
        if (pos.currency?.name !== "UZS" || !env.utils) {
            return;
        }
        const odooFormat = env.utils.formatCurrency;
        // Without the symbol the value goes into an input and is parsed back
        // with the separators of the language: that stays Odoo's.
        env.utils.formatCurrency = (value, hasSymbol = true) =>
            hasSymbol ? formatSom(value) : odooFormat(value, false);
    },
};
registry.category("services").add("billo_som", billoSomService);
