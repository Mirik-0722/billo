import { formatCurrency } from "@web/core/currency";
import { _t } from "@web/core/l10n/translation";
import { ConnectionLostError, RPCError } from "@web/core/network/rpc";
import { uuid } from "@web/core/utils/strings";

/**
 * Idempotency key for one user action (e.g. one form submit). Reuse the same
 * key when the same action is retried, generate a new one for a new action.
 */
export function newRequestKey() {
    if (globalThis.crypto?.randomUUID) {
        return globalThis.crypto.randomUUID();
    }
    // crypto.randomUUID is only available in secure contexts (https/localhost).
    return `${uuid()}-${uuid()}`;
}

/**
 * Classify an error thrown by orm/rpc so pages can render the right state.
 * @returns {"forbidden"|"offline"|"validation"|"error"}
 */
export function errorKind(error) {
    if (error instanceof ConnectionLostError) {
        return "offline";
    }
    if (error instanceof RPCError) {
        const name = error.exceptionName || error.data?.name || "";
        if (name.endsWith("AccessError") || name.endsWith("AccessDenied")) {
            return "forbidden";
        }
        if (name.endsWith("ValidationError") || name.endsWith("UserError")) {
            return "validation";
        }
    }
    return "error";
}

export function errorMessage(error) {
    const kind = errorKind(error);
    if (kind === "offline") {
        return _t("No connection to the server. Check the network and try again.");
    }
    if (error instanceof RPCError) {
        return error.data?.message || error.message;
    }
    return error?.message || _t("Unexpected error.");
}

/** Debounce helper bound to a component lifecycle-free context. */
export function debounce(fn, delay = 300) {
    let timer;
    const debounced = (...args) => {
        clearTimeout(timer);
        timer = setTimeout(() => fn(...args), delay);
    };
    debounced.cancel = () => clearTimeout(timer);
    return debounced;
}

/**
 * Money as shown in Billo: "129 000 so‘m". Decimals (tiyin) appear only when
 * the amount has them; separators and symbol position follow Odoo settings.
 */
export function formatMoney(value, currencyId) {
    if (value === false || value === null || value === undefined) {
        return "";
    }
    return formatCurrency(value, currencyId, { trailingZeros: false });
}

/** "14,84 mln" (Figma KPI cards), whole numbers with spaces below a million: "52 253". */
export function formatMln(value) {
    const v = Number(value) || 0;
    if (Math.abs(v) >= 1e6) {
        return `${(v / 1e6).toFixed(2).replace(".", ",")} ${_t("mln")}`;
    }
    return Math.round(v).toLocaleString("ru-RU").replace(/\u00a0/g, " ");
}

/** Change against a previous value: "+12,4%" ("" when there is nothing to compare). */
export function formatDelta(current, previous) {
    const cur = Number(current) || 0;
    const prev = Number(previous) || 0;
    if (!prev) {
        return "";
    }
    const pct = ((cur - prev) / Math.abs(prev)) * 100;
    return `${pct >= 0 ? "+" : "−"}${Math.abs(pct).toFixed(1).replace(".", ",")}%`;
}
