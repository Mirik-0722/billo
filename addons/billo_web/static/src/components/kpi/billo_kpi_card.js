import { Component } from "@odoo/owl";
import { BilloIcon } from "../icon/billo_icon";

/**
 * KPI card. Colours follow the design order inside a grid (green, blue,
 * amber, purple); ``variant`` forces one of them.
 */
export class BilloKpiCard extends Component {
    static template = "billo_web.BilloKpiCard";
    static components = { BilloIcon };
    static props = {
        label: String,
        value: String,
        hint: { type: String, optional: true },
        icon: { type: String, optional: true }, // sprite name or "fa-..."
        variant: { type: String, optional: true }, // green | blue | amber | purple
        tone: { type: String, optional: true }, // kept for compatibility, not used for colour
        onClick: { type: Function, optional: true },
    };

    get classes() {
        const classes = ["billo-kpi"];
        if (this.props.variant) {
            classes.push(`billo-kpi--${this.props.variant}`);
        }
        if (this.props.onClick) {
            classes.push("billo-kpi--clickable");
        }
        return classes.join(" ");
    }
}
