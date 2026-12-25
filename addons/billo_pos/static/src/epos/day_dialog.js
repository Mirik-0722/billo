import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime } from "@web/core/l10n/dates";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";

const { DateTime } = luxon;
import { formatQty, formatSom } from "./utils";

/**
 * Time on the cashier's clock from a server date ("2026-12-24 04:12:00", UTC).
 * A date that is not today is shown with its day: a day left open overnight
 * must not look like it was opened this morning.
 */
export function dayTime(value, format = null) {
    if (!value) {
        return "";
    }
    try {
        const date = typeof value === "string" ? deserializeDateTime(value) : value;
        return date.toFormat(format || (date.hasSame(DateTime.now(), "day") ? "HH:mm" : "dd.MM HH:mm"));
    } catch {
        return "";
    }
}

/**
 * "The day" of the cash desk: every sale and return since the day was opened,
 * the totals by payment type and the button that closes the day.
 */
export class BilloDayDialog extends Component {
    static template = "billo_pos.DayDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.pos = usePos();
        this.state = useState({ loading: true, error: "", data: null, opened: null });
        onWillStart(() => this.load());
    }
    async load() {
        this.state.loading = true;
        this.state.error = "";
        try {
            this.state.data = await this.pos.data.call("billo.pos", "day_summary", [this.pos.config.id]);
        } catch {
            this.state.error = _t("The sales of the day are shown when the connection is back.");
        }
        this.state.loading = false;
    }
    get title() {
        return _t("Sales of the day");
    }
    get openedLine() {
        const session = this.state.data?.session;
        if (!session?.opened_at) {
            return "";
        }
        return _t("Opened at %(time)s by %(name)s", {
            time: dayTime(session.opened_at, "dd.MM.yyyy HH:mm"),
            name: session.opened_by,
        });
    }
    get unsynced() {
        return this.pos.data.network.unsyncData.length;
    }
    get unsyncedLine() {
        return _t("%s sale(s) of this cash desk are not sent yet: they appear here after the connection is back.", this.unsynced);
    }
    get moreLine() {
        return _t("%s older sale(s) of the day are not listed; the totals include them.", this.state.data?.more || 0);
    }
    som(amount) {
        return formatSom(amount);
    }
    qty(value) {
        return formatQty(value);
    }
    time(order) {
        return dayTime(order.time);
    }
    number(order) {
        // fast food shows the short number the guest hears
        return order.type ? order.number.slice(-3) : order.number;
    }
    typeLabel(order) {
        return order.type === "takeaway" ? _t("Take away") : order.type === "here" ? _t("Here") : "";
    }
    payments(order) {
        return [...new Set(order.payments.map((p) => p.name))].join(", ");
    }
    toggle(order) {
        this.state.opened = this.state.opened === order.id ? null : order.id;
    }
    /** Receipt copy and return: the sales screen, already on this order. */
    openOrder(order) {
        this.props.close();
        this.pos.navigate("TicketScreen", {
            stateOverride: { filter: "SYNCED", search: { fieldName: "RECEIPT_NUMBER", searchTerm: order.reference } },
        });
    }
    closeDay() {
        this.props.close();
        this.pos.closeSession();
    }
}
