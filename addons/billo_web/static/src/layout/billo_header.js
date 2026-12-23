import { Component, useRef, useState, useExternalListener } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { BilloIcon } from "../components/icon/billo_icon";
import { billoPages } from "../core/registries";
import { initials } from "../core/roles";
import { errorMessage } from "../core/utils";
import { BilloProfileDialog } from "./billo_profile_dialog";

export class BilloHeader extends Component {
    static template = "billo_web.BilloHeader";
    static components = { BilloIcon, Dropdown, DropdownItem };
    static props = {
        title: { type: String, optional: true },
        onToggleSidebar: Function,
    };

    setup() {
        this.billo = useService("billo");
        this.billoState = useState(this.billo.state);
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.searchRef = useRef("search");
        this.search = useState({ query: "", open: false, active: 0 });
        // Ctrl+K / Cmd+K focuses the section search (instead of Odoo's command palette).
        useExternalListener(window, "keydown", this.onWindowKeydown, { capture: true });
    }

    get data() {
        return this.billoState.data;
    }
    get userInitials() {
        return initials(this.data?.user.name);
    }
    get isMac() {
        return /Mac|iPhone|iPad/.test(browser.navigator.platform || "");
    }
    get canOpenOdoo() {
        return this.billo.hasRole("admin");
    }

    // ------------------------------------------------------------ quick search
    get searchResults() {
        const query = this.search.query.trim().toLowerCase();
        const items = this.billo.menus
            .filter((menu) => billoPages.contains(menu.page))
            .map((menu) => ({ ...menu, icon: billoPages.get(menu.page).icon || "file" }));
        return query ? items.filter((m) => m.name.toLowerCase().includes(query)) : items;
    }
    onWindowKeydown(ev) {
        if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && ev.key.toLowerCase() === "k" && this.searchRef.el) {
            ev.preventDefault();
            ev.stopPropagation();
            this.searchRef.el.focus();
            this.searchRef.el.select();
        }
    }
    onSearchInput(ev) {
        this.search.query = ev.target.value;
        this.search.active = 0;
        this.search.open = true;
    }
    onSearchFocus() {
        this.search.open = true;
    }
    onSearchBlur() {
        // Let a click on a result land before the list disappears.
        browser.setTimeout(() => (this.search.open = false), 150);
    }
    onSearchKeydown(ev) {
        const results = this.searchResults;
        if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
            ev.preventDefault();
            const step = ev.key === "ArrowDown" ? 1 : -1;
            this.search.active = (this.search.active + step + results.length) % Math.max(results.length, 1);
        } else if (ev.key === "Enter" && results[this.search.active]) {
            ev.preventDefault();
            this.openSection(results[this.search.active]);
        } else if (ev.key === "Escape") {
            this.search.query = "";
            ev.target.blur();
        }
    }
    /** The logo opens the first section of the employee's menu. */
    async openHome() {
        const first = this.billo.menus?.[0];
        if (first) {
            await this.billo.openPage(first.page);
        }
    }
    async openSection(item) {
        this.search.query = "";
        this.search.open = false;
        this.searchRef.el?.blur();
        await this.billo.openPage(item.page);
    }

    // ------------------------------------------------------------------ user
    async selectLanguage(code) {
        if (code === this.data.user.lang) {
            return;
        }
        try {
            await this.billo.setLanguage(code);
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        }
    }
    openPreferences() {
        this.dialog.add(BilloProfileDialog);
    }
    openOdoo() {
        browser.location.href = "/odoo";
    }
    logout() {
        browser.location.href = "/web/session/logout";
    }
    get searchPlaceholder() {
        return _t("Search");
    }
}
