import { Component, useState } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { BilloIcon } from "../components/icon/billo_icon";
import { billoPages } from "../core/registries";
import { displayedRoles, initials, roleLabel } from "../core/roles";

/**
 * Sidebar groups, in display order. A page chooses its group when it is
 * registered: ``billoPages.add("stock", { ..., group: "main" })``.
 */
export function billoMenuGroups() {
    return [
        { key: "main", label: _t("Main") },
        { key: "finance", label: _t("Customers and finance") },
        { key: "system", label: _t("System") },
    ];
}

export class BilloSidebar extends Component {
    static template = "billo_web.BilloSidebar";
    static components = { BilloIcon, Dropdown, DropdownItem };
    static props = {
        currentPage: String,
        open: Boolean,
        onClose: Function,
    };

    setup() {
        this.billo = useService("billo");
        this.billoState = useState(this.billo.state);
    }

    get data() {
        return this.billoState.data;
    }
    get groups() {
        const groups = billoMenuGroups().map((group) => ({ ...group, items: [] }));
        for (const menu of this.billo.menus) {
            if (!billoPages.contains(menu.page)) {
                continue;
            }
            const page = billoPages.get(menu.page);
            const group = groups.find((g) => g.key === page.group) || groups[0];
            group.items.push({ ...menu, icon: page.icon || "file" });
        }
        const cashDeskUrl = this.data?.features?.cash_desk_url;
        if (cashDeskUrl) {
            // A cashier in the back office: the way back to selling.
            groups[0].items.unshift({ id: "cash_desk", name: _t("Cash desk"), icon: "pos", href: cashDeskUrl });
        }
        if (this.billo.hasRole("admin")) {
            groups[2].items.push({
                id: "settings",
                name: _t("Settings"),
                icon: "settings",
                href: "/odoo/settings",
            });
        }
        return groups.filter((group) => group.items.length);
    }

    // ---------------------------------------------------------------- company
    get activeCompanyIds() {
        return this.billo.companies.map((c) => c.id);
    }
    get companyTitle() {
        const companies = this.billo.companies;
        if (companies.length > 1) {
            return _t("All branches");
        }
        return companies[0]?.name || "";
    }
    get companySubtitle() {
        return _t("%(count)s branches · ERP", { count: this.billo.allowedCompanies.length });
    }
    get companyInitial() {
        return (this.companyTitle || "?").slice(0, 1).toUpperCase();
    }
    get canSelectAll() {
        return this.billo.allowedCompanies.length > 1;
    }
    get allSelected() {
        return this.billo.allowedCompanies.length === this.billo.companies.length;
    }
    get showWarehouseCompany() {
        return this.billo.companies.length > 1;
    }
    isOnlyCompany(companyId) {
        return this.activeCompanyIds.length === 1 && this.activeCompanyIds[0] === companyId;
    }
    selectCompany(companyId) {
        if (this.isOnlyCompany(companyId)) {
            return;
        }
        this.billo.setCompanies([companyId]);
    }
    selectAllCompanies() {
        const ids = this.billo.allowedCompanies.map((c) => c.id);
        // Keep the current main company first: it is the default for new records.
        const main = this.data.main_company_id;
        this.billo.setCompanies([main, ...ids.filter((id) => id !== main)]);
    }
    selectWarehouse(warehouseId) {
        this.billo.setWarehouse(warehouseId);
    }

    // ------------------------------------------------------------------- user
    get userInitials() {
        return initials(this.data.user.name);
    }
    get userRole() {
        const [first] = displayedRoles(this.data.roles);
        return first ? roleLabel(first) : "";
    }

    /**
     * Sections open in place (no reload). Ctrl/Cmd/Shift/middle click keep the
     * browser behaviour (new tab) since links carry the real section URL;
     * other links (admin settings) are left to the Odoo router.
     */
    onLinkClick(ev, item) {
        if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey || ev.button !== 0) {
            return;
        }
        this.props.onClose();
        if (item.href) {
            return;
        }
        ev.preventDefault();
        this.billo.openPage(item.page);
    }
}
