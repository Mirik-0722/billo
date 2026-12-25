import { Component, onWillStart, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, formatMoney } from "@billo_web/core/utils";

const NEW_SUPPLIER = "new";

/**
 * Supplier invoice of a warehouse receipt: supplier, the number and date of
 * the supplier's document, purchase prices and VAT. The entry is a vendor
 * bill of Odoo; the server creates and posts it.
 */
export class VendorBillDialog extends Component {
    static template = "billo_accounting.VendorBillDialog";
    static components = { Dialog };
    static props = {
        companyId: [Number, Boolean],
        pickingId: Number,
        onChanged: { type: Function, optional: true },
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.state = useState({
            form: null, loadError: "", partner: "", partnerName: "", partnerTin: "", ref: "", date: "", tax: "",
            prices: {}, busy: false, error: "",
        });
        onWillStart(async () => {
            try {
                const form = await this.orm.call("billo.accounting", "get_vendor_bill_form",
                    [this.props.companyId || false, this.props.pickingId]);
                this.state.form = form;
                // ids stay numbers: Owl marks the option whose value is strictly equal
                this.state.partner = form.partner_id || (form.suppliers.length ? "" : NEW_SUPPLIER);
                this.state.partnerName = form.partner_id ? "" : form.partner;
                this.state.date = form.date;
                this.state.tax = form.tax_id || "";
                this.state.prices = Object.fromEntries(form.lines.map((l) => [l.move_id, l.price ? String(l.price) : ""]));
            } catch (error) {
                this.state.loadError = errorMessage(error);
            }
        });
    }
    get isNewSupplier() {
        return this.state.partner === NEW_SUPPLIER;
    }
    get tax() {
        return this.state.form.taxes.find((t) => String(t.id) === String(this.state.tax)) || null;
    }
    price(line) {
        return Number(String(this.state.prices[line.move_id] || "").replace(/\s/g, "").replace(",", ".")) || 0;
    }
    lineAmount(line) {
        return Math.round(this.price(line) * line.qty * 100) / 100;
    }
    get lineTotal() {
        return this.state.form.lines.reduce((sum, l) => sum + this.lineAmount(l), 0);
    }
    /** A preview only: Odoo computes the posted amounts. */
    get sums() {
        const tax = this.tax;
        const base = this.lineTotal;
        if (!tax) {
            return { untaxed: base, tax: 0, total: base };
        }
        if (tax.included) {
            const untaxed = Math.round((base / (1 + tax.amount / 100)) * 100) / 100;
            return { untaxed, tax: Math.round((base - untaxed) * 100) / 100, total: base };
        }
        const vat = Math.round(base * tax.amount) / 100;
        return { untaxed: base, tax: vat, total: base + vat };
    }
    get canSave() {
        const s = this.state;
        return !s.busy && s.date && this.lineTotal > 0 && (this.isNewSupplier ? s.partnerName.trim().length > 1 : Boolean(s.partner));
    }
    money(value) {
        return formatMoney(value, this.state.form.currency_id);
    }
    date(value) {
        return value ? value.split("-").reverse().join(".") : "";
    }
    qty(value) {
        return String(Math.round(value * 1000) / 1000).replace(".", ",");
    }
    onPrice(line, ev) {
        this.state.prices[line.move_id] = ev.target.value;
    }
    async save() {
        if (!this.canSave) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("billo.accounting", "create_vendor_bill", [this.props.companyId || false, this.props.pickingId, {
                partner_id: this.isNewSupplier ? false : Number(this.state.partner),
                partner_name: this.isNewSupplier ? this.state.partnerName : "",
                partner_tin: this.isNewSupplier ? this.state.partnerTin : "",
                ref: this.state.ref,
                date: this.state.date,
                tax_id: Number(this.state.tax) || false,
                lines: this.state.form.lines.map((l) => ({ move_id: l.move_id, price: this.price(l) })),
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
