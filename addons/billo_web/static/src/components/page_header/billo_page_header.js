import { Component } from "@odoo/owl";

export class BilloPageHeader extends Component {
    static template = "billo_web.BilloPageHeader";
    static props = {
        title: String,
        subtitle: { type: String, optional: true },
        slots: { type: Object, optional: true },
    };
}
