import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { billoPages } from "@billo_web/core/registries";
import { errorKind, errorMessage } from "@billo_web/core/utils";
import { BilloIcon } from "@billo_web/components/icon/billo_icon";
import { BilloPageHeader } from "@billo_web/components/page_header/billo_page_header";
import { BilloState } from "@billo_web/components/state/billo_state";

// Billo serves shops and fast-food places: the sample follows the branch.
const SAMPLE_LINES = [
    { name: "Pampers Premium Care 4", qty: 1, price: 129000 },
    { name: "Heinz grechka kashasi", qty: 2, price: 34500 },
    { name: "Baby nam salfetka 72 dona", qty: 1, price: 18500 },
];
const SAMPLE_LINES_FOOD = [
    { name: "Chizburger", qty: 2, price: 32000 },
    { name: "Kartoshka fri", qty: 1, price: 18000 },
    { name: "Coca-Cola 0,5 l", qty: 2, price: 12000 },
];

/** "Receipt design" (design screen "Chek dizayni"): settings + live sample. */
export class BilloReceiptPage extends Component {
    static template = "billo_pos.ReceiptPage";
    static components = { BilloIcon, BilloPageHeader, BilloState };
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = useState({ status: "loading", error: "", data: null, form: null, companyId: null, allBranches: false, busy: false });
        onWillStart(() => this.load());
    }
    async load() {
        try {
            const data = await this.orm.call("billo.receipt", "get_receipts", []);
            this.state.data = data;
            this.select(this.state.companyId || data.receipts[0]?.company_id);
            this.state.status = "ready";
        } catch (error) {
            const kind = errorKind(error);
            this.state.status = kind === "validation" ? "error" : kind;
            this.state.error = errorMessage(error);
        }
    }
    select(companyId) {
        const receipt = this.state.data.receipts.find((r) => r.company_id === Number(companyId));
        if (receipt) {
            this.state.companyId = receipt.company_id;
            this.state.form = { ...receipt };
        }
    }
    onCompany(ev) {
        this.select(ev.target.value);
    }
    isCompany(id) {
        return this.state.companyId === id;
    }
    isWidth(value) {
        return this.state.form.width === value;
    }
    setWidth(ev) {
        this.state.form.width = ev.target.value;
    }
    money(amount) {
        return String(Math.round(amount)).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");
    }
    get sampleFood() {
        return Boolean(this.state.form?.food);
    }
    get sampleLines() {
        return this.sampleFood ? SAMPLE_LINES_FOOD : SAMPLE_LINES;
    }
    get sampleTotal() {
        return this.sampleLines.reduce((sum, l) => sum + l.qty * l.price, 0);
    }
    get today() {
        return luxon.DateTime.now().toFormat("dd.MM.yyyy");
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            const f = this.state.form;
            await this.orm.call("billo.receipt", "save_receipt", [this.state.companyId, {
                shop: f.shop, branch_line: f.branch_line, footer: f.footer, width: f.width, show_bonus: f.show_bonus,
            }, this.state.allBranches]);
            this.notification.add(
                this.state.allBranches ? _t("Receipt saved for all branches.") : _t("Receipt saved."),
                { type: "success" });
            await this.load();
        } catch (error) {
            this.notification.add(errorMessage(error), { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }
}

billoPages.add("receipt", { component: BilloReceiptPage, icon: "receipt", group: "system", sequence: 88 });
