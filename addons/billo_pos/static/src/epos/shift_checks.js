import { onWillStart, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ClosePosPopup } from "@point_of_sale/app/components/popups/closing_popup/closing_popup";
import { OpeningControlPopup } from "@point_of_sale/app/components/popups/opening_control_popup/opening_control_popup";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { formatSom } from "./utils";
import { dayTime } from "./day_dialog";

/**
 * Closing the day: the day in numbers, terminal and fiscal results compared
 * with the POS (B09, B10). After it the cashier sees "The day is closed" and
 * the cash desk is locked; the next day starts with "Open the day".
 */
patch(ClosePosPopup.prototype, {
    setup() {
        super.setup();
        this.billoChecks = useState({ items: [] });
        this.billoDay = useState({ data: null });
        onWillStart(async () => {
            const [checks, day] = await Promise.allSettled([
                this.pos.data.call("billo.pos", "shift_checks", [this.pos.config.id]),
                this.pos.data.call("billo.pos", "day_summary", [this.pos.config.id, false]),
            ]);
            this.billoChecks.items = checks.status === "fulfilled" ? checks.value : [];
            this.billoDay.data = day.status === "fulfilled" && day.value.open ? day.value : null;
        });
    },
    get billoDayLine() {
        const day = this.billoDay.data;
        if (!day) {
            return "";
        }
        return _t("Day opened at %(time)s · %(count)s sales · %(total)s", {
            time: dayTime(day.session.opened_at),
            count: day.totals.sales,
            total: formatSom(day.totals.net),
        });
    },
    /**
     * Odoo reloads the cash screen right after closing, which opens the next
     * session at once. Billo ends the day instead: a short summary, then the
     * PIN page (branch staff) or the back office (head, accountant).
     */
    async closeSession() {
        const day = this.billoDay.data;
        // not restored: if closing needs a second try, the end is still Billo's
        this.pos.router.close = () => {
            const target = day && !day.pin_user ? "/odoo/billo" : "/web/session/logout?redirect=/web/login/pin";
            const body = day
                ? _t("Sales: %(count)s, total %(total)s. The next day starts with \"Open the day\".", {
                      count: day.totals.sales,
                      total: formatSom(day.totals.net),
                  })
                : _t("The next day starts with \"Open the day\".");
            this.dialog.add(
                AlertDialog,
                { title: _t("The day is closed"), body, confirmLabel: _t("OK"), contentClass: "billo-day-closed" },
                {
                    onClose: () => {
                        window.location.href = target;
                    },
                }
            );
        };
        return super.closeSession(...arguments);
    },
    billoSom(amount) {
        return formatSom(amount);
    },
});

/** Opening the day: the header shows the time at once ("Day · 09:12"). */
patch(OpeningControlPopup.prototype, {
    async confirm() {
        const result = await super.confirm(...arguments);
        if (this.pos.session.state === "opened") {
            this.pos.billoDayOpenedAt = luxon.DateTime.now();
        }
        return result;
    },
});
