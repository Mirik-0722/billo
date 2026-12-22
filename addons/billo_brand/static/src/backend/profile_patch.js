import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { errorMessage } from "@billo_web/core/utils";
import { BilloProfileDialog } from "@billo_web/layout/billo_profile_dialog";

/**
 * Sign-in rule: the network head, the administrator and the accountant use
 * email + password ("Password" tab); every other employee uses only a PIN
 * ("PIN" tab, no password tab).
 */
patch(BilloProfileDialog.prototype, {
    setup() {
        super.setup();
        this.billo = this.env.services.billo;
        Object.assign(this.state, { pin: { current: "", next: "", confirm: "" } });
    },
    get canHavePin() {
        return Boolean(this.billo.data?.pin?.can_have_pin);
    },
    async save() {
        if (this.state.tab !== "pin") {
            return super.save();
        }
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const pin = this.state.pin;
            await this.orm.call("billo.workspace", "change_my_pin", [pin.current, pin.next, pin.confirm]);
            this.notification.add(_t("Your PIN was changed. Use the new PIN from now on."), { type: "success" });
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    },
});
