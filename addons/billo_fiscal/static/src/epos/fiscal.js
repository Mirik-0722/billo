import { onMounted, onWillUnmount, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { ReceiptScreen } from "@point_of_sale/app/screens/receipt_screen/receipt_screen";

/**
 * Fiscal block of the receipt (B10): after the sale is saved the fiscal
 * document is registered by the server; the receipt screen asks its state
 * a few times and puts it on the order (``order.billoFiscal``, read by the
 * Billo receipt). Printing is never blocked by the fiscal service.
 */
patch(ReceiptScreen.prototype, {
    setup() {
        super.setup();
        this.billoFiscalState = useState({ tries: 0 });
        let timer = null;
        const ask = async () => {
            const order = this.currentOrder;
            if (!order || this.pos.data.network.offline || this.billoFiscalState.tries >= 8) {
                return;
            }
            this.billoFiscalState.tries++;
            try {
                const result = await this.pos.data.call("billo.fiscal.document", "pos_status", [[order.uuid]]);
                const fiscal = result[order.uuid];
                if (fiscal) {
                    order.billoFiscal = fiscal;
                    if (fiscal.state === "registered" || fiscal.state === "failed") {
                        return;
                    }
                }
            } catch {
                return;
            }
            timer = setTimeout(ask, 1500);
        };
        onMounted(() => {
            timer = setTimeout(ask, 600);
        });
        onWillUnmount(() => clearTimeout(timer));
    },
});
