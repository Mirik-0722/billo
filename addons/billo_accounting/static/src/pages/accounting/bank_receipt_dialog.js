import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, formatMoney } from "@billo_web/core/utils";

/** Above this share the commission is most likely a wrong amount or wrong days. */
const HIGH_FEE_PERCENT = 5;

/**
 * Bank receipt: what the bank paid for the card, Click or Payme sales of the
 * chosen cash desk days. The difference is the commission. The entry is a
 * bank statement line of Odoo; the server builds and matches it.
 */
export class BankReceiptDialog extends Component {
    static template = "billo_accounting.BankReceiptDialog";
    static components = { Dialog };
    static props = {
        companyId: [Number, Boolean],
        data: Object,
        journalId: Number,
        onChanged: { type: Function, optional: true },
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        const source = this.source;
        this.state = useState({
            picked: Object.fromEntries(source.rows.map((r) => [r.id, true])),
            date: this.props.data.today,
            bank_journal_id: this.props.data.bank_journal_id || "",
            fee_account_id: this.props.data.fee_account_id || "",
            amount: String(Math.round(source.total)),
            ref: "",
            busy: false,
            error: "",
        });
    }
    get source() {
        return this.props.data.sources.find((s) => s.journal_id === this.props.journalId);
    }
    get rows() {
        return this.source.rows.filter((r) => this.state.picked[r.id]);
    }
    get gross() {
        return this.rows.reduce((sum, r) => sum + r.amount, 0);
    }
    get amount() {
        return Number(String(this.state.amount).replace(/\s/g, "").replace(",", ".")) || 0;
    }
    get fee() {
        return Math.round((this.gross - this.amount) * 100) / 100;
    }
    get feePercent() {
        return this.gross > 0 ? Math.round((this.fee / this.gross) * 1000) / 10 : 0;
    }
    get highFee() {
        return this.feePercent > HIGH_FEE_PERCENT;
    }
    get allPicked() {
        return this.rows.length === this.source.rows.length;
    }
    money(value) {
        return formatMoney(value, this.props.data.currency_id);
    }
    date(value) {
        return value ? value.split("-").reverse().join(".") : "";
    }
    toggleAll(ev) {
        for (const row of this.source.rows) {
            this.state.picked[row.id] = ev.target.checked;
        }
        this.state.amount = String(Math.round(this.gross));
    }
    toggle(row, ev) {
        this.state.picked[row.id] = ev.target.checked;
        this.state.amount = String(Math.round(this.gross));
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("billo.accounting", "save_bank_receipt", [this.props.companyId || false, {
                line_ids: this.rows.map((r) => r.id),
                amount: this.amount,
                date: this.state.date,
                bank_journal_id: Number(this.state.bank_journal_id) || false,
                fee_account_id: this.fee > 0 ? Number(this.state.fee_account_id) || false : false,
                ref: this.state.ref,
            }]);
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
