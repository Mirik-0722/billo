import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";

const RECENT_KEY = "billo_epos_notes";
const RECENT_MAX = 8;
export const NOTE_MAX = 60;

function readRecent() {
    try {
        const list = JSON.parse(window.localStorage.getItem(RECENT_KEY) || "[]");
        return Array.isArray(list) ? list.filter((n) => typeof n === "string").slice(0, RECENT_MAX) : [];
    } catch {
        return [];
    }
}

/**
 * Note for one dish of the order ("no onion", "sauce apart"): the kitchen
 * screen and the receipt show it under the dish. The notes typed on this
 * cash desk before are offered as one-tap chips.
 */
export class BilloNoteDialog extends Component {
    static template = "billo_pos.BilloNoteDialog";
    static components = { Dialog };
    static props = { product: String, value: { type: String, optional: true }, onSave: Function, close: Function };

    setup() {
        this.max = NOTE_MAX;
        this.recent = readRecent();
        this.state = useState({ note: this.props.value || "" });
    }
    pick(note) {
        this.state.note = note;
        this.save();
    }
    clear() {
        this.state.note = "";
        this.save();
    }
    save() {
        const note = this.state.note.trim().replace(/\s+/g, " ").slice(0, NOTE_MAX);
        if (note) {
            const recent = [note, ...this.recent.filter((n) => n.toLowerCase() !== note.toLowerCase())].slice(0, RECENT_MAX);
            try {
                window.localStorage.setItem(RECENT_KEY, JSON.stringify(recent));
            } catch {
                // a full or blocked storage only loses the chips
            }
        }
        this.props.onSave(note);
        this.props.close();
    }
}
