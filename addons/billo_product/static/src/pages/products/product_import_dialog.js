import { Component, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, newRequestKey } from "@billo_web/core/utils";
import { BilloTable } from "@billo_web/components/table/billo_table";

const MAX_BYTES = 5 * 1024 * 1024;

/**
 * Product import inside Billo (replaces Odoo's import screen):
 * choose an Excel / CSV file -> check (nothing saved) -> import.
 */
export class ProductImportDialog extends Component {
    static template = "billo_product.ProductImportDialog";
    static components = { Dialog, BilloTable };
    static props = { canSeeCost: { type: Boolean, optional: true }, onDone: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.fileInput = useRef("file");
        this.state = useState({
            step: "file", // file | preview
            fileName: "",
            content: "",
            busy: false,
            error: "",
            preview: null,
            skipErrors: false,
        });
        this.requestKey = newRequestKey();
    }

    // ------------------------------------------------------------------ file
    pickFile() {
        this.fileInput.el.click();
    }
    async onFileChange(ev) {
        const file = ev.target.files[0];
        ev.target.value = "";
        if (!file) {
            return;
        }
        this.state.error = "";
        if (!/\.(xlsx|csv|txt)$/i.test(file.name)) {
            this.state.error = _t("Use an Excel (.xlsx) or CSV file.");
            return;
        }
        if (file.size > MAX_BYTES) {
            this.state.error = _t("The file is too large (max. 5 MB).");
            return;
        }
        const buffer = await file.arrayBuffer();
        let binary = "";
        const bytes = new Uint8Array(buffer);
        for (let i = 0; i < bytes.length; i += 0x8000) {
            binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        }
        this.state.fileName = file.name;
        this.state.content = btoa(binary);
        await this.check();
    }
    downloadTemplate() {
        const header = [_t("Name"), _t("Barcode"), _t("Sale price")];
        if (this.props.canSeeCost) {
            header.push(_t("Cost"));
        }
        header.push(_t("Category"), _t("Unit"), "MXIK", _t("Package code"), _t("Internal reference"));
        const example = ["Pampers 4 (9-14 kg) 52 dona", "4015400736387", "189000"];
        if (this.props.canSeeCost) {
            example.push("150000");
        }
        example.push("", "", "", "", "");
        const csv = "\ufeff" + [header, example].map((row) => row.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(";")).join("\r\n");
        const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
        const link = document.createElement("a");
        link.href = url;
        link.download = "billo-products-template.csv";
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    }

    // ------------------------------------------------------------------- run
    async check() {
        this.state.busy = true;
        this.state.error = "";
        try {
            this.state.preview = await this.orm.call("billo.catalog", "import_products", [
                this.state.fileName,
                this.state.content,
            ], { dry_run: true });
            this.state.step = "preview";
            this.state.skipErrors = false;
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    async runImport() {
        this.state.busy = true;
        this.state.error = "";
        try {
            const result = await this.orm.call("billo.catalog", "import_products", [
                this.state.fileName,
                this.state.content,
            ], { dry_run: false, skip_errors: this.state.skipErrors, request_key: this.requestKey });
            this.notification.add(
                _t("%(count)s products imported.", { count: result.summary.imported }),
                { type: "success" }
            );
            this.props.onDone();
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
    reset() {
        this.state.step = "file";
        this.state.preview = null;
        this.state.fileName = "";
        this.state.content = "";
        this.state.error = "";
        this.requestKey = newRequestKey();
    }

    // ------------------------------------------------------------ formatting
    get toImport() {
        const s = this.state.preview?.summary;
        return s ? s.create + s.update : 0;
    }
    get canImport() {
        const s = this.state.preview?.summary;
        return Boolean(s && this.toImport && (!s.error || this.state.skipErrors) && !this.state.busy);
    }
    columnLabel(field) {
        return {
            name: _t("Name"),
            barcode: _t("Barcode"),
            default_code: _t("Internal reference"),
            list_price: _t("Sale price"),
            standard_price: _t("Cost"),
            category: _t("Category"),
            uom: _t("Unit"),
            billo_mxik_code: "MXIK",
            billo_package_code: _t("Package code"),
        }[field] || field;
    }
    get columns() {
        return [
            { name: "line", label: _t("Row"), class: "billo-num text-muted" },
            { name: "action", label: _t("Action"), slot: true },
            { name: "name", label: _t("Name") },
            { name: "barcode", label: _t("Barcode"), class: "billo-num" },
            { name: "message", label: _t("Comment"), class: "text-danger small" },
        ];
    }
    actionLabel(action) {
        return { create: _t("New"), update: _t("Update"), error: _t("Error") }[action] || action;
    }
    actionTone(action) {
        return { create: "success", update: "primary", error: "danger" }[action] || "";
    }
}
