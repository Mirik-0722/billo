import { patch } from "@web/core/utils/patch";
import { browser } from "@web/core/browser/browser";
import { PosStore } from "@point_of_sale/app/services/pos_store";

// Fallback when live messages do not arrive (network cut, proxy without websocket).
const POLL_MS = 45000;

/**
 * Fast-food cash desk: how many kitchen orders are active and how many are
 * ready to hand over. The server sends the counters with every change of a
 * kitchen order (message "BILLO_KITCHEN"); the list itself is loaded by the
 * "Orders" dialog through its own call.
 */
patch(PosStore.prototype, {
    async initServerData() {
        const result = await super.initServerData(...arguments);
        this.billoStartKitchen();
        return result;
    },
    get billoKitchenOn() {
        return this.config.billo_mode === "food";
    },
    billoStartKitchen() {
        if (this.billoKitchen || !this.billoKitchenOn) {
            return;
        }
        this.billoKitchen = { ready: 0, active: 0, rev: 0 };
        this.data.connectWebSocket("BILLO_KITCHEN", (counts) => this.billoSetKitchen(counts));
        browser.setInterval(() => this.billoKitchenPoll(), POLL_MS);
        browser.addEventListener("online", () => this.billoKitchenPoll());
        browser.addEventListener("focus", () => this.billoKitchenPoll());
        this.billoKitchenPoll();
    },
    /** ``rev`` grows with every change: the open "Orders" dialog reloads on it. */
    billoSetKitchen(counts) {
        if (!counts) {
            return;
        }
        const old = this.billoKitchen;
        const changed = old.ready !== counts.ready || old.active !== counts.active;
        this.billoKitchen = { ready: counts.ready || 0, active: counts.active || 0, rev: old.rev + (changed ? 1 : 0) };
    },
    async billoKitchenPoll() {
        if (!this.billoKitchen || this.billoKitchenPolling || this.data.network.offline || document.hidden) {
            return;
        }
        this.billoKitchenPolling = true;
        try {
            this.billoSetKitchen(await this.data.call("billo.kitchen", "get_desk_orders", [this.config.id, true]));
        } catch {
            // the counter is a hint: the next round asks again
        } finally {
            this.billoKitchenPolling = false;
        }
    },
});
