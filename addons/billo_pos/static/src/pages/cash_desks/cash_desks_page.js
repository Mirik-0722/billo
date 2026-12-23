import { useBilloLive } from "@billo_web/core/live";
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { rpc } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";

/** Add / edit a cash desk: name, branch, warehouse. */
export class CashDeskDialog extends Component {
    static template = "billo_pos.CashDeskDialog";
    static components = { Dialog };
    static props = { desk: { type: Object, optional: true }, data: Object, onSaved: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        const desk = this.props.desk;
        const companyId = desk?.company_id || this.props.data.companies[0]?.id || "";
        this.state = useState({
            name: desk?.name || "",
            companyId,
            warehouseId: desk?.warehouse_id || this.warehousesOf(companyId)[0]?.id || "",
            maxDiscount: desk ? desk.max_discount : 10,
            mode: desk?.mode || "retail",
            // A new cash desk is usually created at the computer it will be.
            connect: !desk && !this.props.data.this_computer,
            busy: false,
            error: "",
        });
    }
    get title() {
        return this.props.desk ? _t("Edit cash desk") : _t("New cash desk");
    }
    warehousesOf(companyId) {
        return this.props.data.warehouses.filter((w) => w.company_id === Number(companyId));
    }
    get warehouses() {
        return this.warehousesOf(this.state.companyId);
    }
    isCompany(id) {
        return Number(this.state.companyId) === id;
    }
    isWarehouse(id) {
        return Number(this.state.warehouseId) === id;
    }
    onCompany(ev) {
        this.state.companyId = Number(ev.target.value);
        this.state.warehouseId = this.warehouses[0]?.id || "";
    }
    onWarehouse(ev) {
        this.state.warehouseId = Number(ev.target.value);
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const saved = await this.orm.call("billo.pos", "save_cash_desk", [this.props.desk?.id || false, {
                name: this.state.name,
                company_id: Number(this.state.companyId) || false,
                warehouse_id: Number(this.state.warehouseId) || false,
                max_discount: this.state.maxDiscount,
                mode: this.state.mode,
            }]);
            if (!this.props.desk && this.state.connect) {
                await rpc("/billo/pos/connect", { config_id: saved.id });
            }
            await this.props.onSaved(saved, !this.props.desk && this.state.connect);
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}

/** Cash desks of the branches (B07 step 1). */
export class BilloCashDesksPage extends Component {
    static template = "billo_pos.CashDesksPage";
    static components = { BilloIcon, BilloPageHeader, BilloState };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({ status: "loading", error: "", data: null, archived: false });
        // Shifts opened or closed at the cash desks show up at once.
        useBilloLive(["shifts"], () => this.state.status === "ready" && this.load());
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.state.data = await this.orm.call("billo.pos", "get_cash_desks", [], {
                include_archived: this.state.archived,
            });
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        }
    }
    moreLabel(count) {
        return _t("+%(count)s more", { count });
    }

    toggleArchived() {
        this.state.archived = !this.state.archived;
        this.load();
    }
    edit(desk = null) {
        this.dialog.add(CashDeskDialog, {
            desk: desk || undefined,
            data: this.state.data,
            onSaved: async (saved, connected) => {
                this.notification.add(
                    connected
                        ? _t("Cash desk added and this computer connected: cashiers can sign in here with their PIN.")
                        : desk ? _t("Cash desk saved.") : _t("Cash desk added."),
                    { type: "success" });
                await this.load();
            },
        });
    }
    /** This computer becomes the cash desk: the PIN page opens here. */
    connect(desk) {
        const current = this.state.data.this_computer;
        this.dialog.add(ConfirmationDialog, {
            title: _t("Connect this computer"),
            body: current
                ? _t("This computer is now “%(old)s”. It will become “%(name)s” (%(branch)s): cashiers sign in here with their PIN and this cash desk opens.",
                    { old: current.name, name: desk.name, branch: desk.company })
                : _t("This computer will become “%(name)s” (%(branch)s): cashiers sign in here with their PIN and this cash desk opens.",
                    { name: desk.name, branch: desk.company }),
            confirmLabel: _t("Connect"),
            confirm: async () => {
                try {
                    await rpc("/billo/pos/connect", { config_id: desk.id });
                    this.notification.add(_t("This computer is now the cash desk “%s”.", desk.name), { type: "success" });
                    await this.load();
                } catch (error) {
                    this.notification.add(errorMessage(error), { type: "danger" });
                }
            },
            cancel: () => {},
        });
    }
    toggleActive(desk) {
        const archive = desk.active;
        this.dialog.add(ConfirmationDialog, {
            title: archive ? _t("Archive cash desk") : _t("Restore cash desk"),
            body: archive
                ? _t("“%(name)s” will be hidden and its cashiers unassigned.", { name: desk.name })
                : _t("“%(name)s” will be available again.", { name: desk.name }),
            confirmLabel: archive ? _t("Archive") : _t("Restore"),
            confirm: async () => {
                try {
                    await this.orm.call("billo.pos", "set_cash_desk_active", [desk.id, !archive]);
                    await this.load();
                } catch (error) {
                    this.notification.add(errorMessage(error), { type: "danger" });
                }
            },
            cancel: () => {},
        });
    }
}

billoPages.add("cash_desks", { component: BilloCashDesksPage, icon: "pos", group: "system", sequence: 85 });
