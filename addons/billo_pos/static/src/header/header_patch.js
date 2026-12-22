import { patch } from "@web/core/utils/patch";
import { BilloHeader } from "@billo_web/layout/billo_header";

/** With cash desks installed, a computer is registered by connecting it to a
 * cash desk: the profile menu item opens the "Cash desks" page. */
patch(BilloHeader.prototype, {
    registerDevice() {
        if (this.billo.menuFor("cash_desks")) {
            return this.billo.openPage("cash_desks");
        }
        return super.registerDevice(...arguments);
    },
});
