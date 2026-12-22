import { Component, onWillUnmount, useRef, useState, onMounted } from "@odoo/owl";
import { debounce } from "../../core/utils";
import { BilloIcon } from "../icon/billo_icon";

/**
 * Search box that also works with hardware barcode scanners: scanners type
 * the code quickly and send Enter, which triggers an immediate search.
 */
export class BilloSearch extends Component {
    static template = "billo_web.BilloSearch";
    static components = { BilloIcon };
    static props = {
        value: { type: String, optional: true },
        placeholder: { type: String, optional: true },
        onSearch: Function,
        autofocus: { type: Boolean, optional: true },
        delay: { type: Number, optional: true },
        icon: { type: String, optional: true },
    };
    static defaultProps = { value: "", delay: 350, icon: "search" };

    setup() {
        this.inputRef = useRef("input");
        this.state = useState({ value: this.props.value });
        this.debounced = debounce((value) => this.props.onSearch(value), this.props.delay);
        onMounted(() => {
            if (this.props.autofocus) {
                this.inputRef.el?.focus();
            }
        });
        onWillUnmount(() => this.debounced.cancel());
    }

    onInput(ev) {
        this.state.value = ev.target.value;
        this.debounced(this.state.value.trim());
    }

    onKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.debounced.cancel();
            this.props.onSearch(this.state.value.trim());
        } else if (ev.key === "Escape" && this.state.value) {
            this.clear();
        }
    }

    clear() {
        this.state.value = "";
        this.debounced.cancel();
        this.props.onSearch("");
        this.inputRef.el?.focus();
    }

    focus() {
        this.inputRef.el?.focus();
        this.inputRef.el?.select();
    }
}
