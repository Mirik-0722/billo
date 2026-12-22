import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import { billoPages } from "../core/registries";
import { errorKind, errorMessage } from "../core/utils";
import { BilloState } from "../components/state/billo_state";
import { BilloHeader } from "./billo_header";
import { BilloSidebar } from "./billo_sidebar";
import { BilloFooter } from "./billo_footer";

/**
 * Client action ``billo.app``: the Billo shell (sidebar, header, footer).
 * It opens on the page given by the action params (``{'page': 'products'}``)
 * and then stays mounted: other sections are swapped in place by
 * ``billo.openPage()`` (single-page navigation, see billo_service.js).
 */
export class BilloApp extends Component {
    static template = "billo_web.BilloApp";
    static components = { BilloHeader, BilloSidebar, BilloFooter, BilloState };
    static props = { ...standardActionServiceProps };

    setup() {
        this.billo = useService("billo");
        this.billoState = useState(this.billo.state);
        this.ui = useState({ sidebarOpen: false });
        this.billoState.page = this.props.action.params?.page || "home";
        onWillStart(() => this.billo.load().catch(() => {}));
        onMounted(() => {
            this.billoState.shellMounted = true;
        });
        onWillUnmount(() => {
            this.billoState.shellMounted = false;
        });
    }

    get pageKey() {
        return this.billoState.page || "home";
    }
    get pageRenderKey() {
        return `${this.pageKey}:${this.billoState.epoch}:${this.billoState.warehouseId || 0}`;
    }
    get pageInfo() {
        return billoPages.get(this.pageKey, null);
    }
    get menu() {
        return this.billo.menus.find((m) => m.page === this.pageKey);
    }
    get title() {
        return this.menu?.name || "";
    }
    get status() {
        if (this.billoState.status === "error") {
            return errorKind(this.billoState.error);
        }
        if (this.billoState.status !== "ready") {
            return "loading";
        }
        if (!this.pageInfo) {
            return "missing";
        }
        if (!this.billo.isPageAllowed(this.pageKey)) {
            return "forbidden";
        }
        return "ready";
    }
    get errorText() {
        return this.billoState.error ? errorMessage(this.billoState.error) : "";
    }
    get missingText() {
        return _t("This section is not installed.");
    }
    get forbiddenText() {
        return _t("You do not have access to this section.");
    }

    retry() {
        this.billo.load({ force: true }).catch(() => {});
    }
    toggleSidebar() {
        this.ui.sidebarOpen = !this.ui.sidebarOpen;
    }
    closeSidebar() {
        this.ui.sidebarOpen = false;
    }
}

registry.category("actions").add("billo.app", BilloApp);
