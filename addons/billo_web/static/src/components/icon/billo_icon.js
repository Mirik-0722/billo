import { Component } from "@odoo/owl";

/** Path of the icon sprite extracted from the Figma file (scripts/figma/figicons.py). */
// Browsers keep the sprite for a week: raise the version when an icon is added.
export const BILLO_ICONS_URL = "/billo_web/static/src/img/icons.svg?v=3";

/**
 * Line icon from the Billo sprite: ``<BilloIcon name="'box'" size="19"/>``.
 * The icon takes the text colour (``currentColor``). Names starting with
 * ``fa-`` fall back to Font Awesome so pages can use icons the design does
 * not have yet.
 */
export class BilloIcon extends Component {
    static template = "billo_web.BilloIcon";
    static props = {
        name: String,
        size: { type: Number, optional: true },
        class: { type: String, optional: true },
    };
    static defaultProps = { size: 19, class: "" };

    get href() {
        return `${BILLO_ICONS_URL}#${this.props.name}`;
    }
    get isFontAwesome() {
        return this.props.name.startsWith("fa-");
    }
}
