import { patch } from "@web/core/utils/patch";
import { browser } from "@web/core/browser/browser";
import { debounce } from "@web/core/utils/timing";
import { PosStore } from "@point_of_sale/app/services/pos_store";

// Fallback when live messages do not arrive (network cut, proxy without
// websocket): the cash desk asks by itself.
const POLL_MS = 45000;

/**
 * Live cash desk: new and changed products, prices and the stock on the
 * cards follow the back office and the other cash desks without signing in
 * again. The server only says *what* changed (message "BILLO_LIVE"); the
 * data is loaded through the usual calls of the cash desk.
 */
patch(PosStore.prototype, {
    async initServerData() {
        const result = await super.initServerData(...arguments);
        this.billoStartLive();
        return result;
    },
    billoStartLive() {
        if (this.billoLive) {
            return;
        }
        this.billoLive = { since: false, products: new Set(), all: false, stock: false, busy: false };
        this.billoLiveFlush = debounce(() => this.billoLiveApply(), 600);
        this.data.connectWebSocket("BILLO_LIVE", (payload) => this.billoOnLive(payload));
        browser.setInterval(() => this.billoLivePoll(), POLL_MS);
        browser.addEventListener("online", () => this.billoLivePoll());
        browser.addEventListener("focus", () => this.billoLivePoll());
        this.billoLivePoll();
    },
    billoOnLive(payload) {
        const live = this.billoLive;
        if (!live || !payload) {
            return;
        }
        live.stock = live.stock || Boolean(payload.stock);
        live.all = live.all || Boolean(payload.all_products);
        for (const id of payload.products || []) {
            live.products.add(id);
        }
        this.billoLiveFlush();
    },
    /** Ask the server what changed since the last answer. */
    async billoLivePoll() {
        const live = this.billoLive;
        if (!live || live.polling || this.data.network.offline || document.hidden) {
            return;
        }
        live.polling = true;
        try {
            const first = !live.since;
            const res = await this.data.call("billo.live", "pos_changes", [this.config.id, live.since]);
            live.since = res.now;
            if (!first) {
                this.billoOnLive({ stock: true, products: res.products, all_products: res.all_products });
            }
        } catch {
            // Offline or an older server: the next round tries again.
        } finally {
            live.polling = false;
        }
    },
    async billoLiveApply() {
        const live = this.billoLive;
        if (live.busy) {
            this.billoLiveFlush();
            return;
        }
        live.busy = true;
        const ids = [...live.products];
        const all = live.all;
        const stock = live.stock;
        live.products.clear();
        live.all = false;
        live.stock = false;
        try {
            if (all || ids.length) {
                await this.billoLoadProducts(all ? null : ids);
            }
            if (stock || all || ids.length) {
                await this.billoLoadStock();
            }
        } finally {
            live.busy = false;
        }
    },
    /** Load new / changed products (archived too, so they leave the screen). */
    async billoLoadProducts(ids) {
        try {
            await this.data.callRelated(
                "product.template",
                "load_product_from_pos",
                [this.config.id, ids ? [["id", "in", ids]] : [], 0, 0],
                { context: { load_archived: true } },
                false
            );
        } catch {
            // Not critical: the products arrive with the next round.
            for (const id of ids || []) {
                this.billoLive.products.add(id);
            }
        }
    },
    /** Stock of this cash desk's warehouse, shown on the product cards. */
    async billoLoadStock() {
        if (this.data.network.offline) {
            return;
        }
        try {
            this.billoStock = await this.data.call("billo.pos", "pos_stock", [this.config.id]);
        } catch {
            // The stock is a hint for the cashier: the sale works without it.
        }
    },
});
