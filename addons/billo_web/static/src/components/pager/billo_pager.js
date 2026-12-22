import { Component } from "@odoo/owl";

export class BilloPager extends Component {
    static template = "billo_web.BilloPager";
    static props = {
        offset: Number,
        limit: Number,
        total: Number,
        onChange: Function,
        disabled: { type: Boolean, optional: true },
    };

    get from() {
        return this.props.total ? this.props.offset + 1 : 0;
    }
    get to() {
        return Math.min(this.props.offset + this.props.limit, this.props.total);
    }
    get hasPrev() {
        return this.props.offset > 0;
    }
    get hasNext() {
        return this.props.offset + this.props.limit < this.props.total;
    }
    prev() {
        this.props.onChange(Math.max(0, this.props.offset - this.props.limit));
    }
    next() {
        this.props.onChange(this.props.offset + this.props.limit);
    }
}
