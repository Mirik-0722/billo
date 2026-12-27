import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";
import { BilloDayDialog, dayTime } from "./day_dialog";

/**
 * Billo ePOS header (design "Windows ePOS"): "billo.", branch / cash desk,
 * cashier, "Lock". Lock ends the browser session and returns to the PIN
 * page of this cash desk; the shift stays open.
 */
patch(Navbar.prototype, {
    get billoBranch() {
        return this.pos.config.company_id?.name || this.pos.company?.name || "";
    },
    get billoCashier() {
        return this.pos.getCashier()?.name || this.pos.user?.name || "";
    },
    get billoUnsynced() {
        return this.pos.data.network.unsyncData.length;
    },
    async billoLock() {
        if (this.billoLocking) {
            return;
        }
        this.billoLocking = true;
        try {
            if (!this.pos.data.network.offline) {
                await this.pos.syncAllOrders();
            }
        } catch {
            // Unsent sales stay in this browser and are sent after the next sign-in.
        }
        window.location.href = "/web/session/logout?redirect=/web/login/pin";
    },
    /** "Day · 09:12": the working day of this cash desk is open since then. */
    get billoDayLabel() {
        const session = this.pos.session;
        // "billoDayOpenedAt": the day was opened on this screen a moment ago
        const time =
            session && session.state !== "opening_control" ? dayTime(this.pos.billoDayOpenedAt || session.start_at) : "";
        return time ? _t("Day · %s", time) : _t("Day");
    },
    get billoDayTitle() {
        return _t("Sales of the day and closing the day");
    },
    billoDay() {
        this.dialog.add(BilloDayDialog, {});
    },
    billoOrders() {
        // the paid sales first: that is what a receipt copy or a return needs
        this.pos.navigate("TicketScreen", { stateOverride: { filter: "SYNCED" } });
    },
    /**
     * Cash in / out: every cash desk with a cash drawer. Not Odoo's flag
     * "_has_cash_move_perm": the browser keeps the settings of the cash desk
     * between visits, so the flag stays as it was before an update. The
     * server checks the right on every movement anyway.
     */
    get billoCashMove() {
        return Boolean(this.pos.config.cash_control);
    },
    billoSell() {
        this.onClickRegister();
    },
    get billoLockTitle() {
        return _t("Lock the cash desk: the next cashier signs in with the PIN");
    },
});
