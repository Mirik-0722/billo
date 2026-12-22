import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { patch } from "@web/core/utils/patch";
import { errorMessage } from "@billo_web/core/utils";
import { BilloHeader } from "@billo_web/layout/billo_header";
import { BilloDeviceDialog } from "./device_dialog";

patch(BilloHeader.prototype, {
    get billoPin() {
        return this.billo.data?.pin || {};
    },
    async reloadBootstrap() {
        await this.billo.load({ force: true });
    },
    registerDevice() {
        this.dialog.add(BilloDeviceDialog, { onDone: () => this.reloadBootstrap() });
    },
    forgetDevice() {
        const device = this.billoPin.device;
        this.dialog.add(ConfirmationDialog, {
            title: _t("Unregister this device"),
            body: _t("PIN sign-in will no longer work on this computer (“%(name)s”).", { name: device.name }),
            confirmLabel: _t("Unregister"),
            confirm: async () => {
                try {
                    await rpc("/billo/device/forget", {});
                    await this.reloadBootstrap();
                } catch (error) {
                    this.notification.add(errorMessage(error), { type: "danger" });
                }
            },
            cancel: () => {},
        });
    },
});
