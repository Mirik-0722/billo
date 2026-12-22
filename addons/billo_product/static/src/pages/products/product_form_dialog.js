import { Component, onMounted, onWillStart, useRef, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { errorMessage, newRequestKey } from "@billo_web/core/utils";
import { CategoryEditDialog } from "./category_dialogs";

/**
 * Quick product form.
 *
 * Saving the product and receiving it into a warehouse are two separate,
 * clearly shown steps:
 *   1. the product is created (or updated) and committed;
 *   2. optionally, a receipt document is created and validated.
 * Each step has its own request key, generated once per step, so pressing
 * "Save" twice, or retrying after a network error, never creates a second
 * product or a second receipt.
 */
export class ProductFormDialog extends Component {
    static template = "billo_product.ProductFormDialog";
    static components = { Dialog };
    static props = {
        close: Function,
        productId: { type: [Number, Boolean], optional: true },
        initialBarcode: { type: String, optional: true },
        options: Object,
        onSaved: { type: Function, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.billo = useService("billo");
        this.nameRef = useRef("name");
        this.priceRef = useRef("price");
        const options = this.props.options;
        this.state = useState({
            loading: Boolean(this.props.productId),
            saving: false,
            error: "",
            product: null, // saved product info
            productStep: "todo", // todo | done | error
            receiptStep: "none", // none | todo | done | error
            receiptMessage: "",
            values: {
                name: "",
                barcode: this.props.initialBarcode || "",
                list_price: "",
                standard_price: "",
                categ_id: options.default_categ_id || "",
                uom_id: options.default_uom_id || "",
                billo_mxik_code: "",
                billo_package_code: "",
                default_code: "",
                is_storable: true,
                track_lots: false,
            },
            receipt: {
                warehouse_id: this.billo.state.warehouseId || "",
                qty: "",
            },
        });
        this.productKey = newRequestKey();
        this.receiptKey = newRequestKey();

        onWillStart(async () => {
            if (!this.props.productId) {
                return;
            }
            try {
                const product = await this.orm.call("billo.catalog", "get_product", [this.props.productId]);
                Object.assign(this.state.values, {
                    name: product.name,
                    barcode: product.barcode,
                    list_price: String(product.list_price ?? ""),
                    standard_price: product.standard_price !== undefined ? String(product.standard_price) : "",
                    categ_id: product.categ_id || "",
                    uom_id: product.uom_id || "",
                    billo_mxik_code: product.mxik,
                    billo_package_code: product.package_code,
                    default_code: product.default_code,
                    is_storable: product.is_storable,
                    track_lots: Boolean(product.track_lots),
                });
                this.state.product = product;
            } catch (error) {
                this.state.error = errorMessage(error);
            } finally {
                this.state.loading = false;
            }
        });
        onMounted(() => this.nameRef.el?.focus());
    }

    get isEdit() {
        return Boolean(this.props.productId);
    }
    get title() {
        return this.isEdit ? _t("Edit product") : _t("New product");
    }
    get options() {
        return this.props.options;
    }
    addCategory() {
        this.dialog.add(CategoryEditDialog, {
            categories: this.options.categories.map((c) => ({ id: c.id, name: c.name, complete_name: c.name })),
            onSaved: (category) => {
                this.options.categories.push({ id: category.id, name: category.complete_name });
                this.options.categories.sort((a, b) => a.name.localeCompare(b.name));
                this.state.values.categ_id = String(category.id);
            },
        });
    }
    get canReceive() {
        return !this.isEdit && Boolean(this.billo.data?.features?.receipts) && this.billo.warehouses.length > 0;
    }
    get wantsReceipt() {
        return (
            this.canReceive &&
            Number(this.state.receipt.qty) > 0 &&
            this.state.values.is_storable &&
            !this.state.values.track_lots
        );
    }
    get finished() {
        return (
            this.state.productStep === "done" &&
            ["none", "done"].includes(this.state.receiptStep)
        );
    }

    buildValues() {
        const v = this.state.values;
        const vals = {
            name: v.name.trim(),
            barcode: v.barcode.trim(), // always text: leading zeros are kept
            list_price: v.list_price === "" ? 0 : Number(v.list_price),
            categ_id: v.categ_id ? Number(v.categ_id) : false,
            uom_id: v.uom_id ? Number(v.uom_id) : false,
            billo_mxik_code: v.billo_mxik_code.trim(),
            billo_package_code: v.billo_package_code.trim(),
            default_code: v.default_code.trim(),
            is_storable: v.is_storable,
            track_lots: v.is_storable && v.track_lots,
        };
        if (this.options.can_see_cost && v.standard_price !== "") {
            vals.standard_price = Number(v.standard_price);
        }
        return vals;
    }

    validate() {
        const v = this.state.values;
        if (!v.name.trim()) {
            return _t("The product name is required.");
        }
        if (/\s/.test(v.barcode.trim())) {
            return _t("The barcode must not contain spaces.");
        }
        for (const [value, label] of [
            [v.list_price, _t("Sale price")],
            [v.standard_price, _t("Cost")],
        ]) {
            if (value !== "" && (isNaN(Number(value)) || Number(value) < 0)) {
                return _t("%(field)s must be a positive number.", { field: label });
            }
        }
        if (this.canReceive && this.state.receipt.qty !== "") {
            const qty = Number(this.state.receipt.qty);
            if (isNaN(qty) || qty < 0) {
                return _t("The quantity must be a positive number.");
            }
            if (qty > 0 && !this.state.receipt.warehouse_id) {
                return _t("Select the warehouse that receives the goods.");
            }
        }
        return "";
    }

    async save() {
        if (this.state.saving) {
            return; // double click
        }
        this.state.error = this.validate();
        if (this.state.error) {
            return;
        }
        this.state.saving = true;
        try {
            if (this.state.productStep !== "done") {
                await this.saveProduct();
            }
            if (this.state.productStep === "done" && this.wantsReceipt && this.state.receiptStep !== "done") {
                await this.receive();
            }
            if (this.finished) {
                this.props.onSaved?.(this.state.product);
                if (this.state.receiptStep === "none") {
                    this.notification.add(_t("Product saved."), { type: "success" });
                    this.props.close();
                }
            }
        } finally {
            this.state.saving = false;
        }
    }

    async saveProduct() {
        try {
            if (this.isEdit) {
                this.state.product = await this.orm.call("billo.catalog", "update_product", [
                    this.props.productId,
                    this.buildValues(),
                ]);
            } else {
                const result = await this.orm.call("billo.catalog", "quick_create", [this.buildValues()], {
                    request_key: this.productKey,
                });
                this.state.product = result.product;
            }
            this.state.productStep = "done";
            this.state.receiptStep = this.wantsReceipt ? "todo" : "none";
        } catch (error) {
            this.state.productStep = "error";
            this.state.error = errorMessage(error);
        }
    }

    async receive() {
        try {
            const result = await this.orm.call("billo.inventory", "create_receipt", [], {
                warehouse_id: Number(this.state.receipt.warehouse_id),
                lines: [{ product_id: this.state.product.id, qty: Number(this.state.receipt.qty) }],
                note: _t("Received from the quick product form"),
                request_key: this.receiptKey,
            });
            this.state.receiptStep = "done";
            this.state.receiptMessage = _t("%(document)s: %(qty)s %(uom)s received.", {
                document: result.name,
                qty: this.state.receipt.qty,
                uom: this.state.product.uom_name,
            });
        } catch (error) {
            this.state.receiptStep = "error";
            this.state.receiptMessage = errorMessage(error);
        }
    }

    onKeydown(ev) {
        if (ev.key !== "Enter" || ev.target.tagName !== "INPUT" || ev.isComposing) {
            return;
        }
        ev.preventDefault();
        if (ev.target.name === "barcode") {
            // Hardware scanners end with Enter: move on instead of submitting.
            this.priceRef.el?.focus();
            return;
        }
        this.save();
    }
}
