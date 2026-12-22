import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import { LoginScreen } from "@point_of_sale/app/screens/login_screen/login_screen";
import { onMounted } from "@odoo/owl";

/**
 * The cashier already signed in with the PIN on this cash desk, so the
 * Odoo "Open register" screen is skipped; exits to the Odoo backend go to
 * Billo instead (the customer never sees Odoo).
 */
patch(PosStore.prototype, {
    get firstPage() {
        if (!this.config.module_pos_hr) {
            this.setCashier(this.user);
            return this.defaultPage;
        }
        return super.firstPage;
    },
    get idleTimeout() {
        // No Odoo screen saver: the cash desk is locked with "Lock" (PIN page).
        return this.config.module_pos_hr ? super.idleTimeout : [];
    },
    redirectToBackend() {
        window.location = "/odoo/billo";
    },
});

patch(LoginScreen.prototype, {
    setup() {
        super.setup();
        onMounted(() => {
            if (!this.pos.config.module_pos_hr) {
                this.openRegister();
            }
        });
    },
});
