import { Component } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { session } from "@web/session";
import { BilloIcon } from "../components/icon/billo_icon";

export class BilloAboutDialog extends Component {
    static template = "billo_web.BilloAboutDialog";
    static components = { Dialog };
    static props = { close: Function };

    setup() {
        this.billo = useService("billo");
    }
    get year() {
        return new Date().getFullYear();
    }
    get database() {
        return session.db || "";
    }
    get companies() {
        return this.billo.companies.map((c) => c.name).join(", ");
    }
}

export class BilloFooter extends Component {
    static template = "billo_web.BilloFooter";
    static components = { BilloIcon };
    static props = {};

    setup() {
        this.dialog = useService("dialog");
    }
    get year() {
        return new Date().getFullYear();
    }
    openAbout() {
        this.dialog.add(BilloAboutDialog);
    }
}
