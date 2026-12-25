import { Component, onWillStart, onWillUnmount, useEffect, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";

// The list follows the live counters of the store; this round only covers missed messages.
const REFRESH_MS = 20000;
const STATE_ORDER = { ready: 0, cooking: 1, new: 2 };

/**
 * "Orders" on the fast-food cash desk: what the kitchen is preparing and what
 * is ready. The cashier hands an order over ("Handed over") and, where there
 * is no kitchen tablet, marks it as ready.
 */
export class BilloKitchenOrdersDialog extends Component {
    static template = "billo_kitchen.OrdersDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.pos = usePos();
        this.state = useState({ loading: true, error: "", orders: [], now: 0, busy: 0 });
        this.rev = this.pos.billoKitchen?.rev;
        onWillStart(() => this.load());
        // a kitchen order changed somewhere (kitchen tablet, another cash desk)
        useEffect((rev) => {
            if (rev !== this.rev) {
                this.load();
            }
        }, () => [this.pos.billoKitchen?.rev]);
        this.timer = setInterval(() => this.load(), REFRESH_MS);
        onWillUnmount(() => clearInterval(this.timer));
    }
    apply(data) {
        this.state.orders = [...data.orders].sort(
            (a, b) => STATE_ORDER[a.state] - STATE_ORDER[b.state] || a.created - b.created);
        this.state.now = data.now;
        this.state.error = "";
        this.pos.billoSetKitchen(data);
        this.rev = this.pos.billoKitchen.rev;
    }
    errorText(error) {
        return error?.data?.message || error?.message || _t("Something went wrong, try again.");
    }
    async load() {
        if (this.state.busy) {
            return;
        }
        try {
            this.apply(await this.pos.data.call("billo.kitchen", "get_desk_orders", [this.pos.config.id]));
        } catch (error) {
            this.state.error = this.pos.data.network.offline ? _t("No connection. Trying again…") : this.errorText(error);
        } finally {
            this.state.loading = false;
        }
    }
    stateLabel(order) {
        return { new: _t("New"), cooking: _t("Cooking"), ready: _t("Ready") }[order.state];
    }
    typeLabel(order) {
        return { here: _t("Here"), takeaway: _t("Take away") }[order.type] || "";
    }
    nextState(order) {
        return order.state === "ready" ? "served" : "ready";
    }
    nextLabel(order) {
        return order.state === "ready" ? _t("Handed over") : _t("Ready");
    }
    /** Minutes the order waits: since it was paid, or since it became ready. */
    minutes(order) {
        const from = order.state === "ready" ? order.since : order.created;
        return Math.max(0, Math.floor((this.state.now - from) / 60));
    }
    async move(order) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = order.id;
        try {
            this.apply(await this.pos.data.call("billo.kitchen", "set_desk_state",
                [this.pos.config.id, order.id, this.nextState(order)]));
        } catch (error) {
            this.state.error = this.errorText(error);
            this.state.busy = 0;
            await this.load();
        } finally {
            this.state.busy = 0;
        }
    }
}
