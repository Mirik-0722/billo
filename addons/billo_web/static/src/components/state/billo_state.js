import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

const DEFAULTS = {
    loading: { icon: "fa-circle-o-notch fa-spin", title: _t("Loading…") },
    empty: { icon: "fa-inbox", title: _t("Nothing here yet") },
    error: { icon: "fa-exclamation-triangle", title: _t("Something went wrong") },
    offline: { icon: "fa-wifi", title: _t("No connection") },
    forbidden: { icon: "fa-lock", title: _t("Access denied") },
    validation: { icon: "fa-exclamation-circle", title: _t("Check the data") },
};

/**
 * Uniform loading / empty / error / offline / forbidden block with an
 * optional retry button and an optional "actions" slot.
 */
export class BilloState extends Component {
    static template = "billo_web.BilloState";
    static props = {
        type: {
            type: String,
            validate: (t) => Object.keys(DEFAULTS).includes(t),
        },
        title: { type: String, optional: true },
        message: { type: String, optional: true },
        onRetry: { type: Function, optional: true },
        compact: { type: Boolean, optional: true },
        slots: { type: Object, optional: true },
    };

    get icon() {
        return DEFAULTS[this.props.type].icon;
    }
    get title() {
        return this.props.title || DEFAULTS[this.props.type].title;
    }
    get canRetry() {
        return this.props.onRetry && !["loading", "empty", "forbidden"].includes(this.props.type);
    }
}
