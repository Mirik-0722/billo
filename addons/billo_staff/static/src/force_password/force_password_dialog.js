import { Component, onMounted, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { BilloApp } from "@billo_web/layout/billo_app";
import { errorMessage } from "@billo_web/core/utils";

/**
 * Shown after a sign-in with an initial password given by a manager:
 * the employee chooses his own password before working.
 */
export class BilloForcePasswordDialog extends Component {
    static template = "billo_staff.ForcePasswordDialog";
    static components = { Dialog };
    static props = { onDone: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({ old: "", password: "", confirm: "", busy: false, error: "" });
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("billo.workspace", "change_my_password", [
                this.state.old, this.state.password, this.state.confirm,
            ]);
            this.notification.add(_t("Your password was changed."), { type: "success" });
            this.props.onDone();
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    logout() {
        window.location.href = "/web/session/logout";
    }
}

patch(BilloApp.prototype, {
    setup() {
        super.setup(...arguments);
        this.billoDialog = useService("dialog");
        onMounted(() => this.billoCheckPassword());
    },
    billoCheckPassword() {
        const data = this.billo.state.data;
        if (!data?.must_change_password) {
            return;
        }
        this.billoDialog.add(
            BilloForcePasswordDialog,
            { onDone: () => (data.must_change_password = false) },
            // Closing it (Escape) does not skip the change.
            { onClose: () => data.must_change_password && this.billoCheckPassword() }
        );
    },
});
