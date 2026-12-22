import { _t } from "@web/core/l10n/translation";

const MANAGEMENT_ROLES = ["admin", "network_head", "branch_manager"];
const FUNCTIONAL_ROLES = ["accountant", "storekeeper", "cashier"];

export function roleLabel(key) {
    return {
        admin: _t("Administrator"),
        network_head: _t("Network head"),
        branch_manager: _t("Branch manager"),
        accountant: _t("Accountant"),
        storekeeper: _t("Storekeeper"),
        cashier: _t("Cashier"),
    }[key];
}

/**
 * Role keys to show for a user: the highest management role, plus the
 * functional roles when the user is not a branch manager (a manager already
 * has them through group implication).
 */
export function displayedRoles(roles = {}) {
    const keys = [];
    const management = MANAGEMENT_ROLES.find((key) => roles[key]);
    if (management) {
        keys.push(management);
    }
    if (!roles.branch_manager) {
        keys.push(...FUNCTIONAL_ROLES.filter((key) => roles[key]));
    }
    return keys;
}

/** Two-letter initials for avatars: "Mirfayz Barotov" -> "MB". */
export function initials(name) {
    const words = (name || "").trim().split(/\s+/).filter(Boolean);
    if (!words.length) {
        return "?";
    }
    const letters = words.length > 1 ? words[0][0] + words[words.length - 1][0] : words[0].slice(0, 2);
    return letters.toUpperCase();
}
