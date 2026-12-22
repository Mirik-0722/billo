import { Component } from "@odoo/owl";

/**
 * Simple data table.
 *
 * columns: [{ name, label, align?: "start"|"end"|"center", class?, format?: (row) => string,
 *             slot?: true }]  -- slot columns are rendered by the "cell" slot.
 */
export class BilloTable extends Component {
    static template = "billo_web.BilloTable";
    static props = {
        columns: Array,
        rows: Array,
        rowKey: { type: String, optional: true },
        onRowClick: { type: Function, optional: true },
        rowClass: { type: Function, optional: true },
        caption: { type: String, optional: true },
        stack: { type: Boolean, optional: true }, // stacked rows on phones
        size: { type: String, optional: true }, // "lg": 64 px rows (Figma Mahsulotlar)
        slots: { type: Object, optional: true },
    };
    static defaultProps = { rowKey: "id" };

    cellValue(row, column) {
        if (column.format) {
            return column.format(row);
        }
        const value = row[column.name];
        if (value === false || value === null || value === undefined) {
            return "";
        }
        if (Array.isArray(value)) {
            return value[1] ?? "";
        }
        return String(value);
    }

    rowClasses(row) {
        const classes = [];
        if (this.props.onRowClick) {
            classes.push("billo-table__row--clickable");
        }
        if (this.props.rowClass) {
            classes.push(this.props.rowClass(row) || "");
        }
        return classes.join(" ");
    }

    alignClass(column) {
        return column.align ? `text-${column.align}` : "";
    }

    onRowClick(row, ev) {
        if (this.props.onRowClick && !ev.target.closest("button, a, input, select")) {
            this.props.onRowClick(row);
        }
    }

    onRowKeydown(row, ev) {
        if (this.props.onRowClick && (ev.key === "Enter" || ev.key === " ")) {
            ev.preventDefault();
            this.props.onRowClick(row);
        }
    }
}
