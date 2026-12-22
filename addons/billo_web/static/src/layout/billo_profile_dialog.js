import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage } from "../core/utils";
import { initials } from "../core/roles";

/** "My profile" inside Billo: name, email, phone and password. */
export class BilloProfileDialog extends Component {
    static template = "billo_web.BilloProfileDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({
            tab: "profile", // profile | password
            loading: true,
            busy: false,
            error: "",
            profile: null,
            form: { name: "", email: "", phone: "" },
            pwd: { old: "", new: "", confirm: "" },
        });
        onWillStart(async () => {
            try {
                this.setProfile(await this.orm.call("billo.workspace", "get_profile", []));
            } catch (error) {
                this.state.error = errorMessage(error);
            } finally {
                this.state.loading = false;
            }
        });
    }
    setProfile(profile) {
        this.state.profile = profile;
        Object.assign(this.state.form, { name: profile.name, email: profile.email, phone: profile.phone });
    }
    get initials() {
        return initials(this.state.form.name || this.state.profile?.name || "");
    }
    setTab(tab) {
        this.state.tab = tab;
        this.state.error = "";
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            if (this.state.tab === "profile") {
                this.setProfile(await this.orm.call("billo.workspace", "save_profile", [{ ...this.state.form }]));
                this.notification.add(_t("Profile saved."), { type: "success" });
                this.props.close();
            } else {
                const { old, new: password, confirm } = this.state.pwd;
                await this.orm.call("billo.workspace", "change_my_password", [old, password, confirm]);
                Object.assign(this.state.pwd, { old: "", new: "", confirm: "" });
                this.notification.add(_t("Password changed."), { type: "success" });
                this.props.close();
            }
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}
