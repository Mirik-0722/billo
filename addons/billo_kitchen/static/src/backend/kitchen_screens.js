import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { browser } from "@web/core/browser/browser";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { errorMessage } from "@billo_web/core/utils";
import { BilloCashDesksPage } from "@billo_pos/pages/cash_desks/cash_desks_page";

/**
 * Links of the kitchen screen and of the order board of every fast-food
 * branch. A link is a secret: who has it sees the tickets (kitchen) or the
 * numbers (board), so it can be replaced here.
 */
export class KitchenScreensDialog extends Component {
    static template = "billo_kitchen.ScreensDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.state = useState({ rows: null, error: "", copied: "" });
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.state.rows = await this.orm.call("billo.kitchen", "get_screens", []);
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
    url(path) {
        return browser.location.origin + path;
    }
    async copy(key, path) {
        try {
            await browser.navigator.clipboard.writeText(this.url(path));
            this.state.copied = key;
        } catch {
            this.state.copied = "";
        }
    }
    reset(row) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Replace the links"),
            body: _t("The screens opened with the old links stop working. Open the new links on the tablet and on the TV."),
            confirmLabel: _t("Replace"),
            cancelLabel: _t("Close"),
            confirm: async () => {
                try {
                    const fresh = await this.orm.call("billo.kitchen", "reset_links", [row.company_id]);
                    Object.assign(row, fresh);
                    this.state.copied = "";
                } catch (error) {
                    this.state.error = errorMessage(error);
                }
            },
            cancel: () => {},
        });
    }
}

patch(BilloCashDesksPage.prototype, {
    get billoHasFoodDesk() {
        return this.state.data.desks.some((desk) => desk.mode === "food" && desk.active);
    },
    billoOpenKitchenScreens() {
        this.dialog.add(KitchenScreensDialog, {});
    },
});
