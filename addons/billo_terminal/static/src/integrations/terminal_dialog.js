import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage } from "@billo_web/core/utils";
import { integrationDialogs } from "@billo_integrations/pages/integrations/integrations_page";

const EMPTY = {
    name: "", provider: "demo", bank: "", model: "", connection: "cloud", endpoint: "", test_mode: true,
    amount_unit: "tiyin", supports_refund: true, supports_status: true, timeout: 60, demo_scenario: "approve", secret: "",
};

/** “Bank terminal” card: one terminal per cash desk, unfinished payments. */
export class TerminalDialog extends Component {
    static template = "billo_terminal.Dialog";
    static components = { Dialog };
    static props = { onChanged: { type: Function, optional: true }, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ data: null, deskId: null, form: { ...EMPTY }, hasSecret: false, busy: false, error: "", resolve: {} });
        onWillStart(() => this.load());
    }
    async load() {
        this.state.data = await this.orm.call("billo.terminal.settings", "get_settings", []);
    }
    edit(desk) {
        const t = desk.terminal;
        this.state.deskId = desk.id;
        this.state.error = "";
        this.state.form = t ? { ...EMPTY, ...t, secret: "" } : { ...EMPTY, name: `${desk.name} terminal` };
        this.state.hasSecret = Boolean(t?.has_secret);
    }
    cancel() {
        this.state.deskId = null;
    }
    async save(remove = false) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const vals = remove ? { remove: true } : { ...this.state.form };
            this.state.data = await this.orm.call("billo.terminal.settings", "save_terminal", [this.state.deskId, vals]);
            this.state.deskId = null;
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    async resolve(problem, state) {
        const note = (this.state.resolve[problem.op_id] || "").trim();
        this.state.error = "";
        try {
            await this.orm.call("billo.terminal.payment", "resolve_manually", [problem.op_id, state, note]);
            await this.load();
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        }
    }
    async check(problem) {
        this.state.error = "";
        try {
            await this.orm.call("billo.terminal.payment", "check_status", [problem.op_id]);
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

integrationDialogs.add("terminal", TerminalDialog);
