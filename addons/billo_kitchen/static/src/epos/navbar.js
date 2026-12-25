import { patch } from "@web/core/utils/patch";
import { Navbar } from "@point_of_sale/app/components/navbar/navbar";
import { BilloKitchenOrdersDialog } from "./orders_dialog";

/**
 * Fast-food cash desk: the "Orders" button of the header shows how many
 * orders are ready to hand over and opens the list.
 */
patch(Navbar.prototype, {
    get billoKitchenOn() {
        return this.pos.billoKitchenOn;
    },
    get billoKitchenReady() {
        return this.pos.billoKitchen?.ready || 0;
    },
    billoKitchenOrders() {
        this.dialog.add(BilloKitchenOrdersDialog, {});
    },
});
