import { Component, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";

/**
 * "Add customer" at the cash desk: the phone finds the customer (one phone =
 * one customer, B06); an unknown phone is registered with the name.
 */
export class BilloCustomerDialog extends Component {
    static template = "billo_pos.BilloCustomerDialog";
    static components = { Dialog };
    static props = { onSelect: Function, close: Function };

    setup() {
        this.pos = usePos();
        this.state = useState({ phone: "", name: "", found: null, notFound: false, busy: false, error: "" });
    }
    errorText(error) {
        return error?.data?.message || error?.message || _t("Something went wrong, try again.");
    }
    onPhone(ev) {
        this.state.phone = ev.target.value;
        this.state.found = null;
        this.state.notFound = false;
        this.state.error = "";
    }
    async find() {
        if (this.state.busy || !this.state.phone.trim()) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const res = await this.pos.data.call("billo.crm", "find_customer", [this.state.phone]);
            this.state.phone = res.phone || this.state.phone;
            this.state.found = res.found ? res.customer : null;
            this.state.notFound = !res.found;
        } catch (error) {
            this.state.error = this.errorText(error);
        } finally {
            this.state.busy = false;
        }
    }
    async register() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const customer = await this.pos.data.call("billo.crm", "register_customer", [this.state.phone, this.state.name]);
            await this.choose(customer, true);
        } catch (error) {
            this.state.error = this.errorText(error);
            this.state.busy = false;
        }
    }
    async choose(customer, busyAlready = false) {
        if (this.state.busy && !busyAlready) {
            return;
        }
        this.state.busy = true;
        try {
            const [partner] = await this.pos.data.read("res.partner", [customer.id]);
            this.props.onSelect(partner);
            this.props.close();
        } catch (error) {
            this.state.error = this.errorText(error);
        } finally {
            this.state.busy = false;
        }
    }
    submit() {
        if (this.state.found) {
            return this.choose(this.state.found);
        }
        if (this.state.notFound) {
            return this.register();
        }
        return this.find();
    }
}
