import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { errorMessage } from "@billo_web/core/utils";
import { integrationDialogs } from "@billo_integrations/pages/integrations/integrations_page";

/**
 * “Click / Payme” card. The providers, their settings fields and the
 * environments come from the server (one adapter class per provider), so a
 * new provider appears here without a change of this dialog. Secret keys are
 * write-only: the server tells only whether one is saved.
 */
export class PayDialog extends Component {
    static template = "billo_pay.Dialog";
    static components = { Dialog };
    static props = { onChanged: { type: Function, optional: true }, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ data: null, edit: null, form: null, busy: false, error: "", forget: false, resolve: {} });
        onWillStart(() => this.load());
    }
    async load() {
        this.state.data = await this.orm.call("billo.pay.settings", "get_settings", []);
    }
    account(branch, provider) {
        return branch.accounts[provider.code] || null;
    }
    statusOf(branch, provider) {
        const account = this.account(branch, provider);
        if (!account || !account.active) {
            return "off";
        }
        return account.environment === "demo" ? "demo" : "on";
    }
    get provider() {
        return this.state.data.providers.find((p) => p.code === this.state.edit.provider);
    }
    get branch() {
        return this.state.data.branches.find((b) => b.id === this.state.edit.branch);
    }
    get saved() {
        return this.account(this.branch, this.provider);
    }
    envLabel(environment) {
        return environment.available ? environment.label : _t("%s — not connected yet", environment.label);
    }
    get keysTitle() {
        return _t("Keys of the contract with %s", this.provider.label);
    }
    get forgetQuestion() {
        return _t("Switch %s off in this branch and erase its saved keys?", this.provider.label);
    }
    edit(branch, provider) {
        const account = this.account(branch, provider);
        const values = {};
        for (const field of provider.fields) {
            values[field.key] = field.secret ? "" : account?.values[field.key] || "";
        }
        this.state.edit = { branch: branch.id, provider: provider.code };
        this.state.form = {
            environment: account?.environment || "demo",
            demo_scenario: account?.demo_scenario || "approve",
            values,
        };
        this.state.error = "";
        this.state.forget = false;
    }
    cancel() {
        this.state.edit = null;
    }
    hasSecret(field) {
        return Boolean(this.saved?.secrets[field.key]);
    }
    async save(extra = {}) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const { branch, provider } = this.state.edit;
            const vals = extra.forget ? { forget: true } : { active: true, ...this.state.form, ...extra };
            this.state.data = await this.orm.call("billo.pay.settings", "save_account", [branch, provider, vals]);
            this.state.edit = null;
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    askForget() {
        this.state.forget = true;
    }
    cancelForget() {
        this.state.forget = false;
    }
    async resolve(problem, state) {
        const note = (this.state.resolve[problem.op_id] || "").trim();
        this.state.error = "";
        try {
            await this.orm.call("billo.pay.payment", "resolve_manually", [problem.op_id, state, note]);
            await this.load();
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
    async check(problem) {
        this.state.error = "";
        try {
            await this.orm.call("billo.pay.payment", "check_status", [problem.op_id]);
            await this.load();
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
    onNote(problem, ev) {
        this.state.resolve[problem.op_id] = ev.target.value;
    }
}

integrationDialogs.add("online_pay", PayDialog);
