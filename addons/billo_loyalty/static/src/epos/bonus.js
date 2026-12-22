import { onMounted, useEffect, useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { formatSom } from "@billo_pos/epos/utils";

/** Bonus of a customer at the cash desk, cached per partner for the session. */
async function loadBonus(pos, partnerId, force = false) {
    pos.billoBonusCache ||= {};
    if (!partnerId || pos.data.network.offline) {
        return null;
    }
    if (!force && pos.billoBonusCache[partnerId]) {
        return pos.billoBonusCache[partnerId];
    }
    try {
        const info = await pos.data.call("billo.loyalty", "pos_info", [partnerId, pos.config.id]);
        pos.billoBonusCache[partnerId] = info;
        return info;
    } catch {
        return null;
    }
}

function bonusMethod(pos) {
    return (pos.config.payment_method_ids || []).find((m) => m.billo_is_bonus);
}

patch(ProductScreen.prototype, {
    setup() {
        super.setup();
        this.billoBonusState = useState({ info: null });
        useEffect(
            (partnerId) => {
                this.billoBonusState.info = null;
                if (partnerId) {
                    loadBonus(this.pos, partnerId).then((info) => {
                        if (this.currentOrder?.getPartner()?.id === partnerId) {
                            this.billoBonusState.info = info;
                        }
                    });
                }
            },
            () => [this.currentOrder?.getPartner()?.id]
        );
    },
    get billoBonusLabel() {
        const info = this.billoBonusState.info;
        if (!info?.enabled) {
            return "";
        }
        return _t("Bonus: %s", formatSom(info.balance * info.point_value));
    },
});

/**
 * "Pay with bonus": the points are reserved on the server (serialized per
 * customer, so two cash desks cannot spend them twice) and paid with the
 * bonus payment method; the reservation becomes "spent" when the sale is
 * saved. Not available offline. A return gives the bonus part back.
 */
patch(PaymentScreen.prototype, {
    setup() {
        super.setup();
        this.billoBonus = useState({ info: null, applied: 0, busy: false, error: "", refund: null });
        onMounted(() => this.billoLoadBonus());
    },
    get billoBonusMethod() {
        return bonusMethod(this.pos);
    },
    get billoBonusAmount() {
        return this.billoBonus.applied || 0;
    },
    get billoBonusOffline() {
        return this.pos.data.network.offline;
    },
    get billoBonusVisible() {
        return Boolean(this.billoBonusMethod && this.currentOrder.getPartner());
    },
    async billoLoadBonus() {
        const partner = this.currentOrder.getPartner();
        if (!partner || !this.billoBonusMethod || this.billoBonusOffline) {
            return;
        }
        if (this.billoIsRefund) {
            await this.billoLoadRefundBonus();
            return;
        }
        this.billoBonus.info = await loadBonus(this.pos, partner.id, true);
    },
    /** A return: the bonus part of the original sale goes back as points. */
    async billoLoadRefundBonus() {
        const origin = this.currentOrder.lines.find((l) => l.refunded_orderline_id)?.refunded_orderline_id?.order_id;
        if (!origin?.id) {
            return;
        }
        try {
            const info = await this.pos.data.call("billo.loyalty", "refund_info", [origin.id, this.pos.config.id]);
            const left = Math.max(0, info.bonus_paid - info.bonus_returned);
            if (!left || !info.total) {
                return;
            }
            const share = Math.round((info.bonus_paid * Math.abs(this.billoDue)) / info.total);
            const back = Math.min(left, share, Math.abs(this.billoDue));
            this.billoBonus.refund = back;
            this.billoBonus.applied = -back;
        } catch {
            // without the information the whole return is paid in money
        }
    },
    get billoBonusBalance() {
        const info = this.billoBonus.info;
        return info ? formatSom(info.balance * info.point_value) : "";
    },
    /** Most that bonus can pay for this check. */
    get billoBonusMax() {
        const info = this.billoBonus.info;
        if (!info?.enabled || this.billoIsRefund) {
            return 0;
        }
        const step = info.point_value || 1;
        const byShare = (this.billoDue * info.max_redeem_percent) / 100;
        const available = info.available_amount + (this.billoBonus.applied || 0);
        return Math.floor(Math.min(byShare, available) / step) * step;
    },
    async billoUseBonus() {
        const amount = this.billoBonusMax;
        if (!amount || this.billoBonus.busy || this.billoBonusOffline) {
            return;
        }
        this.billoBonus.busy = true;
        this.billoBonus.error = "";
        try {
            const result = await this.pos.data.call("billo.loyalty", "reserve", [
                this.currentOrder.getPartner().id, amount, this.currentOrder.uuid, this.pos.config.id, this.billoDue,
            ]);
            this.billoBonus.applied = result.amount;
            this.billoBonus.info = { ...this.billoBonus.info, available_amount: result.available * this.billoBonus.info.point_value };
        } catch (error) {
            this.billoBonus.error = error?.data?.message || error?.message || _t("The bonus could not be reserved.");
        } finally {
            this.billoBonus.busy = false;
        }
    },
    async billoCancelBonus() {
        if (this.billoIsRefund || !this.billoBonus.applied) {
            return;
        }
        this.billoBonus.busy = true;
        try {
            await this.pos.data.call("billo.loyalty", "release", [
                this.currentOrder.getPartner().id, this.currentOrder.uuid, this.pos.config.id,
            ]);
            this.billoBonus.applied = 0;
            await this.billoLoadBonus();
        } catch (error) {
            this.billoBonus.error = error?.data?.message || error?.message || "";
        } finally {
            this.billoBonus.busy = false;
        }
    },
    billoExtraPayments(add) {
        super.billoExtraPayments(add);
        if (this.billoBonus.applied && this.billoBonusMethod) {
            add(this.billoBonusMethod, this.billoBonus.applied);
        }
    },
    billoBack() {
        if (this.billoBonus.applied > 0 && !this.billoBonusOffline) {
            // back to the cart: the reservation is given back
            this.pos.data.call("billo.loyalty", "release", [
                this.currentOrder.getPartner().id, this.currentOrder.uuid, this.pos.config.id,
            ]).catch(() => {});
        }
        this.billoBonus.applied = 0;
        super.billoBack();
    },
    formatBonus(amount) {
        return formatSom(amount);
    },
});
