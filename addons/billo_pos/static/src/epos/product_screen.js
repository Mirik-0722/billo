import { onMounted } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { NumberPopup } from "@point_of_sale/app/components/popups/number_popup/number_popup";
import { BilloCustomerDialog } from "./customer_dialog";
import { BilloNoteDialog } from "./note_dialog";
import { categoryColor, formatQty, formatSom } from "./utils";

/**
 * Billo ePOS sale screen (design "Windows ePOS — Savdo"): search / scanner,
 * category tabs, product cards with the stock of this cash desk, cart with
 * customer, quantities and total, "Go to payment".
 */
patch(ProductScreen.prototype, {
    setup() {
        super.setup();
        Object.assign(this.state, { billoCateg: 0 });
        // Loaded by the store (live.js): also refreshed while the screen is open.
        onMounted(() => this.pos.billoLoadStock());
    },
    formatSom(amount, withCurrency = true) {
        return formatSom(amount, withCurrency);
    },
    // ------------------------------------------------ shop or fast food
    /** Fast-food cash desk (kind of the cash desk, set in "Cash desks"). */
    get billoFood() {
        return this.pos.config.billo_mode === "food";
    },
    get billoSearchPlaceholder() {
        return this.billoFood ? _t("Type the name of a dish") : _t("Scan the barcode or type the name");
    },
    get billoGlyph() {
        // "?v=2": browsers keep the icon file for a week, the dish was added later
        return this.billoFood ? "/billo_web/static/src/img/icons.svg?v=2#dish" : "/billo_web/static/src/img/icons.svg#box";
    },
    get billoCartTitle() {
        return this.billoFood ? _t("Order") : _t("Cart");
    },
    get billoCartEmpty() {
        return this.billoFood ? _t("Tap a dish to add it to the order.") : _t("Scan a product or tap its card.");
    },
    /** "Here" unless the cashier chose "Take away". */
    get billoOrderType() {
        return this.currentOrder?.billo_order_type || "here";
    },
    billoSetOrderType(type) {
        if (this.currentOrder) {
            this.currentOrder.billo_order_type = type;
        }
    },
    /** Fast food: a note for one dish, shown in the kitchen and on the receipt. */
    billoNote(line) {
        this.dialog.add(BilloNoteDialog, {
            product: line.getFullProductName(),
            value: line.getCustomerNote() || "",
            onSave: (note) => line.setCustomerNote(note),
        });
    },
    billoTemplates() {
        return this.pos.models["product.template"].getAll();
    },
    get billoCategories() {
        const seen = new Map();
        for (const product of this.billoTemplates()) {
            const categ = product.categ_id;
            if (categ && product.available_in_pos && !seen.has(categ.id)) {
                seen.set(categ.id, { id: categ.id, name: categ.name });
            }
        }
        return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
    },
    billoSelectCateg(id) {
        this.state.billoCateg = id;
    },
    get billoSearch() {
        return this.pos.searchProductWord || "";
    },
    billoOnSearch(ev) {
        this.pos.searchProductWord = ev.target.value;
    },
    get billoNotFound() {
        return _t("Nothing found for “%s”.", this.billoSearch);
    },
    billoClearSearch() {
        this.pos.searchProductWord = "";
    },
    /**
     * Enter in the search field. A scanner "types" the barcode and presses
     * Enter: when the cursor stands in the field the product still goes
     * straight to the cart (as a scan anywhere else on the screen does).
     */
    billoOnSearchKey(ev) {
        if (ev.key !== "Enter") {
            return;
        }
        const word = this.billoSearch.trim();
        if (!word) {
            return;
        }
        if (this.billoLooksLikeBarcode(word)) {
            ev.preventDefault();
            ev.stopPropagation();
            this.pos.searchProductWord = "";
            this.barcodeReader.scan(word);
            return;
        }
        this.onPressEnterKey();
    },
    billoLooksLikeBarcode(word) {
        if (/\s/.test(word)) {
            return false;
        }
        // digits only (EAN-8 … GS1) or exactly the barcode of a known product
        return /^\d{6,}$/.test(word) || Boolean(this.pos.models["product.product"].getBy("barcode", word));
    },
    get billoProducts() {
        const word = this.billoSearch.trim();
        let products = this.billoTemplates();
        if (this.state.billoCateg) {
            products = products.filter((p) => p.categ_id?.id === this.state.billoCateg);
        }
        if (word) {
            products = this.pos.getProductsBySearchWord(word, products);
        }
        return this.pos.orderProductBySequenceAndFav(this.pos.filterExcludedProducts(products));
    },
    billoProductPrice(product) {
        try {
            return formatSom(product.getTaxDetails().total_included);
        } catch {
            return formatSom(product.list_price);
        }
    },
    billoIconColor(product) {
        return `background-color: ${categoryColor(product.categ_id?.id)}`;
    },
    /** Stock of this cash desk minus what is already in the cart. */
    billoStockLabel(product) {
        const stock = this.pos.billoStock;
        if (!stock || !product.is_storable) {
            return "";
        }
        const left = (stock[product.id] || 0) - (this.state.quantityByProductTmplId?.[product.id] || 0);
        return _t("%s pcs", formatQty(left));
    },
    billoStockLow(product) {
        const stock = this.pos.billoStock;
        if (!stock || !product.is_storable) {
            return false;
        }
        return (stock[product.id] || 0) - (this.state.quantityByProductTmplId?.[product.id] || 0) <= 0;
    },
    // ---------------------------------------------------------------- cart
    get billoLines() {
        return (this.currentOrder?.lines || []).filter((line) => !line.combo_parent_id);
    },
    get billoItemCount() {
        return formatQty(this.billoLines.reduce((sum, line) => sum + line.getQuantity(), 0));
    },
    billoLineQty(line) {
        return formatQty(line.getQuantity());
    },
    billoLineTotal(line) {
        return formatSom(line.displayPrice, false);
    },
    billoChangeQty(line, delta) {
        const qty = line.getQuantity() + delta;
        if (qty <= 0) {
            this.currentOrder.removeOrderline(line);
            return;
        }
        const result = line.setQuantity(qty);
        if (result && result !== true && result.title) {
            this.notification.add(result.body || result.title, { type: "warning" });
        }
    },
    /** Quantity typed in: 24 packs are not 24 taps; kilograms may have decimals. */
    billoSetQty(line) {
        if (line.refunded_orderline_id) {
            return; // a return: the quantity is chosen on the sale being returned
        }
        this.dialog.add(NumberPopup, {
            title: _t("Quantity"),
            subtitle: line.getFullProductName(),
            startingValue: "",
            getPayload: (value) => {
                const qty = parseFloat(String(value).replace(",", "."));
                if (isNaN(qty) || qty <= 0 || qty > 99999) {
                    this.notification.add(_t("Enter a quantity greater than 0."), { type: "danger" });
                    return;
                }
                const result = line.setQuantity(qty);
                if (result && result !== true && result.title) {
                    this.notification.add(result.body || result.title, { type: "warning" });
                }
            },
        });
    },
    /** Line discount: cashiers up to the limit of the cash desk, managers up to 100%. */
    get billoCanDiscount() {
        return Boolean(this.pos.config.manual_discount) && this.billoMaxDiscount > 0;
    },
    get billoMaxDiscount() {
        const cashier = this.pos.getCashier();
        if (cashier?.billo_discount_unlimited) {
            return 100;
        }
        return Math.max(0, Math.min(100, this.pos.config.billo_cashier_max_discount ?? 0));
    },
    billoLineDiscount(line) {
        return line.discount ? `−${formatQty(line.discount)}%` : "";
    },
    billoDiscount(line) {
        const max = this.billoMaxDiscount;
        this.dialog.add(NumberPopup, {
            title: _t("Discount, %"),
            subtitle: _t("Up to %s%", formatQty(max)),
            startingValue: line.discount ? String(line.discount) : "",
            getPayload: (value) => {
                const pct = parseFloat(String(value).replace(",", "."));
                if (isNaN(pct) || pct < 0 || pct > max) {
                    this.notification.add(_t("The discount must be from 0 to %s%.", formatQty(max)), { type: "danger" });
                    return;
                }
                this.pos.setDiscountFromUI(line, pct);
            },
        });
    },
    billoRemoveLine(line) {
        this.currentOrder.removeOrderline(line);
    },
    get billoTotal() {
        return formatSom(this.currentOrder?.displayPrice || 0);
    },
    get billoPartner() {
        return this.currentOrder?.getPartner();
    },
    billoAddCustomer() {
        this.dialog.add(BilloCustomerDialog, {
            onSelect: (partner) => this.currentOrder.setPartner(partner),
        });
    },
    billoRemoveCustomer() {
        this.currentOrder.setPartner(false);
    },
    billoPay() {
        if (this.billoFood && !this.currentOrder.billo_order_type) {
            this.currentOrder.billo_order_type = "here";
        }
        if (!this.currentOrder.isEmpty()) {
            this.pos.pay();
        }
    },
});
