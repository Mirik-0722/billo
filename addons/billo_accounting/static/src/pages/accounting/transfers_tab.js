import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { useService } from "@web/core/utils/hooks";
import { formatFloat } from "@web/views/fields/formatters";
import { errorMessage } from "@billo_web/core/utils";
import { TransferView } from "@billo_inventory/pages/stock/transfer_view";
import { accountingTabs } from "./accounting_page";

/** Transfers between legal entities waiting for the accountant (B04). */
export class TransfersTab extends Component {
    static template = "billo_accounting.TransfersTab";
    static props = { companyId: [Number, Boolean], period: String, data: Object, filters: Object };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.state = useState({ rows: [], error: "", loaded: false });
        onWillStart(() => this.load());
    }
    async load() {
        try {
            this.state.rows = await this.orm.call("billo.inventory", "get_transfers_to_approve", []);
            this.state.error = "";
        } catch (error) {
            this.state.error = errorMessage(error);
        }
        this.state.loaded = true;
    }
    date(value) {
        return value ? formatDateTime(deserializeDateTime(value)) : "";
    }
    qty(value) {
        return formatFloat(value, { digits: [16, 3], trailingZeros: false });
    }
    open(row) {
        this.dialog.add(TransferView, { transferId: row.id, onChange: () => this.load() });
    }
}

accountingTabs.add("transfers", {
    label: _t("Transfers"),
    component: TransfersTab,
    sequence: 65,
    isVisible: (page) => Boolean(page.state.filters?.is_accountant),
});
