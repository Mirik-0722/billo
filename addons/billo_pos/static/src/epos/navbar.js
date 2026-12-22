import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";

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
    billoOrders() {
        this.pos.navigate("TicketScreen");
    },
    billoSell() {
        this.onClickRegister();
    },
    get billoLockTitle() {
        return _t("Lock the cash desk: the next cashier signs in with the PIN");
    },
});
