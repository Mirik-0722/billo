import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDate, formatDateTime } from "@web/core/l10n/dates";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, formatMoney } from "@billo_web/core/utils";

/** New customer or change of name / phone (managers). */
export class CustomerEditDialog extends Component {
    static template = "billo_crm.CustomerEditDialog";
    static components = { Dialog };
    static props = { customer: { type: Object, optional: true }, onSaved: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        const c = this.props.customer;
        this.state = useState({ name: c?.name || "", phone: c?.phone || "", busy: false, error: "" });
    }
    get title() {
        return this.props.customer ? _t("Edit customer") : _t("New customer");
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const saved = await this.orm.call("billo.crm", "save_customer", [
                this.props.customer?.id || false, this.state.name, this.state.phone,
            ]);
            await this.props.onSaved(saved);
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}

/** Customer card: profile, purchases of the user's branches, edit, merge. */
export class CustomerDialog extends Component {
    static template = "billo_crm.CustomerDialog";
    static components = { Dialog };
    static props = { customerId: Number, canMerge: Boolean, onChanged: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({ loading: true, error: "", data: null, mergePhone: "", merging: false });
        onWillStart(() => this.load());
    }
    async load(id = this.props.customerId) {
        try {
            this.state.data = await this.orm.call("billo.crm", "get_customer", [id]);
            this.state.error = "";
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.loading = false;
        }
    }
    count(value) {
        return _t("%(count)s purchases", { count: value || 0 });
    }
    money(value, currencyId) {
        return formatMoney(value || 0, currencyId || this.state.data.currency_id);
    }
    date(value) {
        return value ? formatDate(deserializeDateTime(value)) : "";
    }
    dateTime(value) {
        return value ? formatDateTime(deserializeDateTime(value)) : "";
    }
    edit() {
        this.dialog.add(CustomerEditDialog, {
            customer: this.state.data,
            onSaved: (data) => {
                this.state.data = data;
                this.props.onChanged();
            },
        });
    }
    async merge() {
        const phone = this.state.mergePhone.trim();
        if (!phone || this.state.merging) {
            return;
        }
        this.state.merging = true;
        try {
            const found = await this.orm.call("billo.crm", "get_customers", [phone, 0, 2]);
            const other = found.customers.find((c) => c.id !== this.state.data.id);
            if (!other) {
                this.notification.add(_t("No other customer with this number."), { type: "warning" });
                return;
            }
            this.dialog.add(ConfirmationDialog, {
                title: _t("Merge customers"),
                body: _t(
                    "“%(other)s” (%(phone)s) will be merged into “%(name)s”: purchases and bonus move here, the duplicate is deleted. This cannot be undone.",
                    { other: other.name, phone: other.phone, name: this.state.data.name }
                ),
                confirmLabel: _t("Merge"),
                confirm: async () => {
                    try {
                        this.state.data = await this.orm.call("billo.crm", "merge_customers", [this.state.data.id, other.id]);
                        this.state.mergePhone = "";
                        this.notification.add(_t("Customers merged."), { type: "success" });
                        this.props.onChanged();
                    } catch (error) {
                        this.notification.add(errorMessage(error), { type: "danger" });
                    }
                },
                cancel: () => {},
            });
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        } finally {
            this.state.merging = false;
        }
    }
}
