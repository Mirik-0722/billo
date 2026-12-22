import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage } from "@billo_web/core/utils";
import { integrationDialogs } from "@billo_integrations/pages/integrations/integrations_page";

const EMPTY = {
    provider: "demo", tin: "", device_id: "", test_mode: true, certified: false, device_tested: false,
    responsible_id: false, pos_config_ids: [], demo_scenario: "ok", secret: "",
};

/** “Tax and fiscalization” card: one setting per branch (STIR), stopped receipts. */
export class FiscalDialog extends Component {
    static template = "billo_fiscal.Dialog";
    static components = { Dialog };
    static props = { onChanged: { type: Function, optional: true }, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ data: null, companyId: null, form: { ...EMPTY }, hasSecret: false, busy: false, error: "" });
        onWillStart(() => this.load());
    }
    async load() {
        this.state.data = await this.orm.call("billo.fiscal.settings", "get_settings", []);
    }
    get company() {
        return this.state.data?.companies.find((c) => c.id === this.state.companyId);
    }
    edit(company) {
        const c = company.config;
        this.state.companyId = company.id;
        this.state.error = "";
        this.state.form = c ? { ...EMPTY, ...c, secret: "" } : { ...EMPTY, tin: (company.vat || "").replace(/\D/g, "") };
        this.state.hasSecret = Boolean(c?.has_secret);
    }
    back() {
        this.state.companyId = null;
    }
    toggleDesk(id) {
        const ids = this.state.form.pos_config_ids;
        this.state.form.pos_config_ids = ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id];
    }
    async save(remove = false) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const vals = remove ? { remove: true } : { ...this.state.form, responsible_id: Number(this.state.form.responsible_id) || false };
            this.state.data = await this.orm.call("billo.fiscal.settings", "save_config", [this.state.companyId, vals]);
            this.state.companyId = null;
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    async retry(doc) {
        this.state.error = "";
        try {
            await this.orm.call("billo.fiscal.document", "retry", [doc.id]);
            await this.load();
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
}

integrationDialogs.add("fiscal", FiscalDialog);
