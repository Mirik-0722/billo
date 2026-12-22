import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage } from "@billo_web/core/utils";
import { integrationDialogs } from "@billo_integrations/pages/integrations/integrations_page";

const EMPTY = { token: "", chat_id: "", lang: "uz_UZ", notify_sales: true, notify_refunds: true };

/** “Telegram bot” card: bot and chat of each branch, test message, unsent messages. */
export class TelegramDialog extends Component {
    static template = "billo_telegram.Dialog";
    static components = { Dialog };
    static props = { onChanged: { type: Function, optional: true }, close: Function };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ data: null, companyId: null, form: { ...EMPTY }, hasToken: false, busy: false, error: "", info: "" });
        onWillStart(() => this.load());
    }
    async load() {
        this.state.data = await this.orm.call("billo.telegram.settings", "get_settings", []);
    }
    get company() {
        return this.state.data?.companies.find((c) => c.id === this.state.companyId);
    }
    edit(company) {
        const b = company.bot;
        this.state.companyId = company.id;
        this.state.error = "";
        this.state.info = "";
        this.state.form = b ? { ...EMPTY, ...b, token: "" } : { ...EMPTY };
        this.state.hasToken = Boolean(b?.has_token);
    }
    back() {
        this.state.companyId = null;
        this.state.info = "";
    }
    async run(fn) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        this.state.info = "";
        try {
            await fn();
            this.props.onChanged?.();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    save(remove = false) {
        return this.run(async () => {
            const vals = remove ? { remove: true } : { ...this.state.form };
            this.state.data = await this.orm.call("billo.telegram.settings", "save_bot", [this.state.companyId, vals]);
            this.state.hasToken = this.state.hasToken || Boolean(this.state.form.token);
            this.state.form.token = "";
            if (remove) {
                this.state.companyId = null;
            }
        });
    }
    checkChat() {
        return this.run(async () => {
            const result = await this.orm.call("billo.telegram.settings", "check_chat", [this.state.companyId]);
            this.state.info = result.title;
            await this.load();
        });
    }
    sendTest() {
        return this.run(async () => {
            const result = await this.orm.call("billo.telegram.settings", "send_test", [this.state.companyId]);
            await this.load();
            if (result.state !== "sent") {
                this.state.error = result.error || result.state;
            } else {
                this.state.info = "✓";
            }
        });
    }
    resend(message) {
        return this.run(async () => {
            await this.orm.call("billo.telegram.settings", "resend", [message.id]);
            await this.load();
        });
    }
}

integrationDialogs.add("telegram", TelegramDialog);
