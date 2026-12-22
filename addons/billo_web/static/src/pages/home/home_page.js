import { Component, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "../../core/registries";
import { BilloPageHeader } from "../../components/page_header/billo_page_header";
import { BilloIcon } from "../../components/icon/billo_icon";
import { displayedRoles, roleLabel } from "../../core/roles";

export class BilloHomePage extends Component {
    static template = "billo_web.HomePage";
    static components = { BilloPageHeader, BilloIcon };
    static props = {};

    setup() {
        this.billo = useService("billo");
        this.billoState = useState(this.billo.state);
        this.action = useService("action");
    }

    get data() {
        return this.billoState.data;
    }
    get greeting() {
        return _t("Hello, %(name)s", { name: this.data.user.name });
    }
    get languageName() {
        const lang = this.data.languages.find((l) => l.code === this.data.user.lang);
        return lang ? lang.name : this.data.user.lang;
    }
    get sections() {
        return this.billo.menus
            .filter((m) => m.page !== "home" && billoPages.contains(m.page))
            .map((m) => ({ ...m, icon: billoPages.get(m.page).icon || "file" }));
    }
    get roles() {
        return displayedRoles(this.data.roles).map(roleLabel);
    }
    open(section) {
        this.billo.openPage(section.page);
    }
}

billoPages.add("home", { component: BilloHomePage, icon: "store", group: "main", sequence: 1 });
