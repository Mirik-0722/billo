import { Component, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { errorMessage } from "@billo_web/core/utils";

/** Register the current browser as a cash desk (PIN sign-in device). */
export class BilloDeviceDialog extends Component {
    static template = "billo_brand.DeviceDialog";
    static components = { Dialog };
    static props = { onDone: Function, close: Function };

    setup() {
        this.billo = useService("billo");
        this.notification = useService("notification");
        const companies = this.billo.companies;
        this.state = useState({
            name: _t("Cash desk 1"),
            companyId: companies[0]?.id || false,
            busy: false,
            error: "",
        });
    }
    get companies() {
        return this.billo.companies;
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const device = await rpc("/billo/device/register", {
                name: this.state.name,
                company_id: Number(this.state.companyId),
            });
            this.notification.add(
                _t("This computer is now the cash desk “%(name)s”. Employees can sign in with their PIN.", {
                    name: device.name,
                }),
                { type: "success" }
            );
            await this.props.onDone();
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}
