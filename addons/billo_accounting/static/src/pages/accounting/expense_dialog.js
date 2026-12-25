import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, formatMoney } from "@billo_web/core/utils";

const NEW_TYPE = "new";

/**
 * Expense dialog. Without ``line`` it enters an expense paid from a cash or
 * bank account. With ``line`` (cash taken out of a cash desk) it says what
 * that money was: an expense of some type, or cash taken to the bank. The
 * server posts both through a statement line of Odoo.
 */
export class ExpenseDialog extends Component {
    static template = "billo_accounting.ExpenseDialog";
    static components = { Dialog };
    static props = {
        companyId: [Number, Boolean],
        line: { type: Object, optional: true },
        onChanged: { type: Function, optional: true },
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.state = useState({
            form: null, loadError: "", kind: "expense", branch: "", type: "", typeName: "", account: "", amount: "",
            date: "", journal: "", note: "", busy: false, error: "",
        });
        onWillStart(async () => {
            try {
                const form = await this.orm.call("billo.accounting", "get_expense_form", [this.props.companyId || false]);
                this.state.form = form;
                // ids stay numbers: Owl marks the option whose value is strictly equal
                this.state.branch = form.branches.length === 1 ? form.branches[0].id : (this.props.companyId || "");
                this.state.date = form.today;
            } catch (error) {
                this.state.loadError = errorMessage(error);
            }
        });
    }
    get line() {
        return this.props.line || null;
    }
    get title() {
        return this.props.line ? _t("Cash taken from the cash desk") : _t("Add an expense");
    }
    get branch() {
        const form = this.state.form;
        if (this.line) {
            return form.branches.find((b) => b.name === this.line.branch) || form.branches[0];
        }
        return form.branches.find((b) => String(b.id) === String(this.state.branch)) || null;
    }
    get types() {
        const branch = this.branch;
        return branch ? this.state.form.types.filter((t) => t.root_id === branch.root_id) : [];
    }
    get accounts() {
        const branch = this.branch;
        return branch ? this.state.form.accounts.filter((a) => a.root_id === branch.root_id) : [];
    }
    /** Cash and bank accounts of the branch and of its legal entity. */
    get journals() {
        const branch = this.branch;
        if (!branch) {
            return [];
        }
        const own = this.state.form.journals.filter((j) => j.company_id === branch.id || j.company_id === branch.root_id);
        return this.line ? own.filter((j) => j.kind === "bank") : own;
    }
    get isNewType() {
        return this.state.type === NEW_TYPE;
    }
    get isDeposit() {
        return Boolean(this.line) && this.state.kind === "deposit";
    }
    get amount() {
        return Number(String(this.state.amount).replace(/\s/g, "").replace(",", ".")) || 0;
    }
    get typeOk() {
        const s = this.state;
        return this.isNewType ? s.typeName.trim().length > 1 && Boolean(s.account) : Boolean(s.type);
    }
    get canSave() {
        const s = this.state;
        if (s.busy || !this.branch) {
            return false;
        }
        if (this.isDeposit) {
            return Boolean(s.journal);
        }
        if (this.line) {
            return this.typeOk;
        }
        return this.typeOk && this.amount > 0 && Boolean(s.date) && Boolean(s.journal);
    }
    money(value) {
        return formatMoney(value, this.state.form.currency_id);
    }
    date(value) {
        return value ? value.split("-").reverse().join(".") : "";
    }
    journalName(journal) {
        return journal.name;
    }
    setKind(kind) {
        this.state.kind = kind;
        this.state.journal = "";
        this.state.error = "";
    }
    onBranch() {
        // the lists below belong to the branch
        this.state.type = "";
        this.state.journal = "";
        this.state.account = "";
    }
    typeValues() {
        return this.isNewType
            ? { type_id: false, type_name: this.state.typeName, account_id: Number(this.state.account) || false }
            : { type_id: Number(this.state.type) || false };
    }
    async save() {
        if (!this.canSave) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        const company = this.props.companyId || false;
        try {
            if (this.isDeposit) {
                await this.orm.call("billo.accounting", "assign_cash_out",
                    [company, this.line.id, { kind: "deposit", journal_id: Number(this.state.journal) }]);
            } else if (this.line) {
                await this.orm.call("billo.accounting", "assign_cash_out",
                    [company, this.line.id, { kind: "expense", ...this.typeValues() }]);
            } else {
                await this.orm.call("billo.accounting", "save_expense", [company, {
                    branch_id: this.branch.id, ...this.typeValues(), amount: this.amount, date: this.state.date,
                    journal_id: Number(this.state.journal), note: this.state.note,
                }]);
            }
            if (this.props.onChanged) {
                await this.props.onChanged();
            }
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}
