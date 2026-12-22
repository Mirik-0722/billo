import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "@billo_web/core/registries";
import { roleLabel } from "@billo_web/core/roles";
import { errorKind, errorMessage } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";

const EMPTY_FORM = () => ({
    id: false,
    name: "",
    email: "",
    phone: "",
    role: "cashier",
    company_ids: [],
    company_id: "",
    pos_config_id: "",
    pin: "",
    pin_confirm: "",
    password: "",
    password_confirm: "",
    has_pin: false,
    active: true,
});

/**
 * Employees and rights (design screens 02 and 03): list with branch / role
 * filters, then the employee form in the same page (no Odoo screen).
 */
export class BilloStaffPage extends Component {
    static template = "billo_staff.StaffPage";
    static components = { BilloIcon, BilloPageHeader, BilloState };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({
            status: "loading",
            error: "",
            options: null,
            staff: [],
            companyId: "",
            role: "",
            archived: false,
            mode: "list", // list | form
            form: EMPTY_FORM(),
            formError: "",
            saving: false,
        });
        onWillStart(async () => {
            try {
                this.state.options = await this.orm.call("billo.staff", "get_options", []);
            } catch (error) {
                this.setError(error);
                return;
            }
            await this.load();
        });
    }

    // ------------------------------------------------------------------ list
    setError(error) {
        const kind = errorKind(error);
        this.state.status = kind === "validation" ? "error" : kind;
        this.state.error = errorMessage(error);
    }
    async load() {
        try {
            this.state.staff = await this.orm.call("billo.staff", "get_staff", [], {
                company_id: this.state.companyId ? Number(this.state.companyId) : false,
                role: this.state.role || false,
                include_archived: this.state.archived,
            });
            this.state.status = "ready";
        } catch (error) {
            this.setError(error);
        }
    }
    onFilter(field, ev) {
        this.state[field] = ev.target.value;
        this.load();
    }
    toggleArchived() {
        this.state.archived = !this.state.archived;
        this.load();
    }
    get roles() {
        return this.state.options?.roles || [];
    }
    get companies() {
        return this.state.options?.companies || [];
    }
    roleLabel(key) {
        return roleLabel(key) || key;
    }
    branchesLabel(member) {
        if (member.all_companies && this.companies.length > 1) {
            return _t("All branches");
        }
        return member.companies.join(", ") || "—";
    }
    statusLabel(member) {
        return {
            active: _t("Active"),
            invited: _t("Invitation sent"),
            first_login: _t("Waiting for the first sign-in"),
            archived: _t("Archived"),
        }[member.status];
    }

    // ------------------------------------------------------------------ form
    openNew() {
        const form = EMPTY_FORM();
        const first = this.state.companyId ? Number(this.state.companyId) : this.companies[0]?.id;
        if (first) {
            form.company_ids = [first];
            form.company_id = first;
        }
        form.role = this.roles.includes("cashier") ? "cashier" : this.roles[0];
        this.state.form = form;
        this.state.formError = "";
        this.state.mode = "form";
    }
    async openEdit(member) {
        if (!member.can_edit) {
            return;
        }
        try {
            const data = await this.orm.call("billo.staff", "get_employee", [member.id]);
            this.state.form = { ...EMPTY_FORM(), ...data, pos_config_id: data.pos_config_id || "" };
            this.state.formError = "";
            this.state.mode = "form";
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        }
    }
    backToList() {
        this.state.mode = "list";
        this.load();
    }
    /** Sign-in rule: only the head, the administrator and the accountant use a password. */
    get usesPin() {
        return (this.state.options?.pin_roles || []).includes(this.state.form.role);
    }
    get emailRequired() {
        return (this.state.options?.email_roles || []).includes(this.state.form.role);
    }
    isFilterCompany(companyId) {
        return String(companyId) === String(this.state.companyId);
    }
    isMain(companyId) {
        return Number(this.state.form.company_id) === companyId;
    }
    isAllowed(companyId) {
        return this.state.form.company_ids.includes(companyId);
    }
    toggleCompany(companyId) {
        const form = this.state.form;
        if (this.isAllowed(companyId)) {
            form.company_ids = form.company_ids.filter((id) => id !== companyId);
            if (Number(form.company_id) === companyId) {
                form.company_id = form.company_ids[0] || "";
                form.pos_config_id = "";
            }
        } else {
            form.company_ids = [...form.company_ids, companyId];
            if (!form.company_id) {
                form.company_id = companyId;
            }
        }
    }
    onMainCompany(ev) {
        this.state.form.company_id = Number(ev.target.value) || "";
        this.state.form.pos_config_id = "";
    }
    get allowedCompanies() {
        return this.companies.filter((c) => this.isAllowed(c.id));
    }
    get posConfigs() {
        const companyId = Number(this.state.form.company_id);
        return (this.state.options?.pos_configs || []).filter((c) => c.company_id === companyId);
    }
    get posConfigName() {
        const id = Number(this.state.form.pos_config_id);
        return (this.state.options?.pos_configs || []).find((c) => c.id === id)?.name;
    }
    /** "Access rights" summary of the selected role (right column). */
    get access() {
        const role = this.state.form.role;
        const open = _t("Open");
        const closed = _t("Closed");
        const manager = ["branch_manager", "network_head", "admin"].includes(role);
        const sales = role === "cashier" ? this.posConfigName || _t("Cash desk") : manager ? open : closed;
        return [
            { label: _t("Role"), value: this.roleLabel(role) },
            { label: _t("Branches"), value: _t("%(count)s branches", { count: this.state.form.company_ids.length }) },
            { label: _t("Sales"), value: sales },
            { label: _t("Warehouse"), value: ["storekeeper", "branch_manager", "network_head", "admin"].includes(role) ? open : closed },
            { label: _t("Reports"), value: manager || role === "accountant" ? open : closed },
            {
                label: _t("Employee management"),
                value: role === "admin" || role === "network_head" ? open : role === "branch_manager" ? _t("Cashiers and storekeepers") : closed,
            },
            { label: _t("Sign-in"), value: this.usesPin ? _t("PIN on the cash desk") : _t("Email and password") },
        ];
    }
    async save() {
        if (this.state.saving) {
            return;
        }
        const form = this.state.form;
        this.state.saving = true;
        this.state.formError = "";
        try {
            const vals = {
                name: form.name,
                email: form.email,
                phone: form.phone,
                role: form.role,
                company_ids: form.company_ids,
                company_id: Number(form.company_id) || false,
                pos_config_id: Number(form.pos_config_id) || false,
                pin: this.usesPin ? form.pin : "",
                pin_confirm: this.usesPin ? form.pin_confirm : "",
                password: this.usesPin ? "" : form.password,
                password_confirm: this.usesPin ? "" : form.password_confirm,
            };
            const saved = await this.orm.call("billo.staff", "save_employee", [form.id || false, vals]);
            let message = form.id ? _t("Employee saved.") : _t("Employee added.");
            if (!this.usesPin && vals.password) {
                message = _t("%(message)s Sign-in: %(login)s with the password you gave. A new password is asked at the first sign-in.",
                    { message, login: saved.login });
            } else if (!form.id && !this.usesPin && saved.email) {
                message = _t("Employee added. An invitation was sent to %(email)s.", { email: saved.email });
            }
            this.notification.add(message, { type: "success", sticky: !!vals.password });
            this.backToList();
        } catch (error) {
            this.state.formError = errorMessage(error);
        } finally {
            this.state.saving = false;
        }
    }
    toggleActive() {
        const form = this.state.form;
        const archive = form.active;
        this.dialog.add(ConfirmationDialog, {
            title: archive ? _t("Archive employee") : _t("Restore employee"),
            body: archive
                ? _t("%(name)s will no longer be able to sign in.", { name: form.name })
                : _t("%(name)s will be able to sign in again.", { name: form.name }),
            confirmLabel: archive ? _t("Archive") : _t("Restore"),
            confirm: async () => {
                try {
                    await this.orm.call("billo.staff", "set_employee_active", [form.id, !archive]);
                    this.backToList();
                } catch (error) {
                    this.notification.add(errorMessage(error), { type: "danger" });
                }
            },
            cancel: () => {},
        });
    }
}

billoPages.add("staff", { component: BilloStaffPage, icon: "users", group: "system", sequence: 80 });
