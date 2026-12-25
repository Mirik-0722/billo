import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, formatMoney } from "@billo_web/core/utils";

/**
 * Accounting policy of the legal entity: is the cost of the goods sold posted
 * with every closed cash desk day, and to which accounts. The entries are
 * made by Odoo; this dialog only stores the choice of the accountant.
 */
export class PolicyDialog extends Component {
    static template = "billo_accounting.PolicyDialog";
    static components = { Dialog };
    static props = { companyId: [Number, Boolean], onChanged: { type: Function, optional: true }, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ data: null, form: null, busy: false, error: "" });
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.apply(await this.orm.call("billo.accounting", "get_policy", [this.props.companyId || false]));
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
    apply(data) {
        this.state.data = data;
        this.state.form = {
            method: data.method,
            stock_account_id: data.stock_account_id || "",
            cogs_account_id: data.cogs_account_id || "",
        };
    }
    money(value) {
        return formatMoney(value, this.state.data.currency_id);
    }
    get stockGap() {
        const d = this.state.data;
        return Math.round(d.stock_value - d.stock_balance);
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        const form = this.state.form;
        try {
            this.apply(await this.orm.call("billo.accounting", "save_policy", [this.state.data.company_id, {
                method: form.method,
                stock_account_id: Number(form.stock_account_id) || false,
                cogs_account_id: Number(form.cogs_account_id) || false,
            }]));
            if (this.props.onChanged) {
                await this.props.onChanged();
            }
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}
