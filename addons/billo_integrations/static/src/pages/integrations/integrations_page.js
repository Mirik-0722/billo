import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage } from "@billo_web/core/utils";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";

/** Settings dialogs of the cards: ``registry.category("billo_integration_dialogs").add(key, Dialog)``. */
export const integrationDialogs = registry.category("billo_integration_dialogs");

/** “Integrations” (design screen “Integratsiyalar”). */
export class BilloIntegrationsPage extends Component {
    static template = "billo_integrations.Page";
    static components = { BilloPageHeader, BilloState, BilloIcon };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.billo = useService("billo");
        this.state = useState({ status: "loading", error: "", cards: [] });
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.state.cards = await this.orm.call("billo.integrations", "get_cards", []);
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        }
    }
    canOpen(card) {
        return Boolean((card.dialog && integrationDialogs.contains(card.dialog)) || card.page);
    }
    open(card) {
        if (card.dialog && integrationDialogs.contains(card.dialog)) {
            this.dialog.add(integrationDialogs.get(card.dialog), { onChanged: () => this.load() });
        } else if (card.page) {
            this.billo.openPage(card.page);
        }
    }
}

billoPages.add("integrations", { component: BilloIntegrationsPage, icon: "plug", group: "system", sequence: 86 });
