import { onWillStart, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ClosePosPopup } from "@point_of_sale/app/components/popups/closing_popup/closing_popup";
import { formatSom } from "./utils";

/** Shift closing: terminal and fiscal results compared with the POS (B09, B10). */
patch(ClosePosPopup.prototype, {
    setup() {
        super.setup();
        this.billoChecks = useState({ items: [] });
        onWillStart(async () => {
            try {
                this.billoChecks.items = await this.pos.data.call("billo.pos", "shift_checks", [this.pos.config.id]);
            } catch {
                this.billoChecks.items = [];
            }
        });
    },
    billoSom(amount) {
        return formatSom(amount);
    },
});
