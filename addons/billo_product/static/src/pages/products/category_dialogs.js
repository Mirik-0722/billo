import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { Dialog } from "@web/core/dialog/dialog";
import { useService } from "@web/core/utils/hooks";
import { errorMessage } from "@billo_web/core/utils";

/** Add or rename a product category (optionally inside a parent). */
export class CategoryEditDialog extends Component {
    static template = "billo_product.CategoryEditDialog";
    static components = { Dialog };
    static props = {
        category: { type: Object, optional: true },
        categories: Array, // [{ id, complete_name | name }]
        onSaved: Function,
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        const c = this.props.category;
        this.state = useState({ name: c?.name || "", parentId: c?.parent_id || "", busy: false, error: "" });
    }
    get title() {
        return this.props.category ? _t("Edit category") : _t("New category");
    }
    get parents() {
        const own = this.props.category;
        // A category cannot go inside itself or one of its sub-categories.
        return this.props.categories.filter((c) => {
            if (!own) {
                return true;
            }
            const label = c.complete_name || c.name;
            const ownLabel = own.complete_name || own.name;
            return c.id !== own.id && !label.startsWith(ownLabel + " / ");
        });
    }
    async save() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        this.state.error = "";
        try {
            const category = await this.orm.call("billo.catalog", "save_category", [
                this.props.category?.id || false,
                this.state.name,
                this.state.parentId ? Number(this.state.parentId) : false,
            ]);
            await this.props.onSaved(category);
            this.props.close();
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.busy = false;
        }
    }
}

/** Category list with add / rename / delete, inside Billo. */
export class CategoriesDialog extends Component {
    static template = "billo_product.CategoriesDialog";
    static components = { Dialog };
    static props = { onChanged: Function, close: Function };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({ loading: true, error: "", categories: [], canEdit: false });
        this.changed = false;
        onWillStart(() => this.load());
    }
    async load() {
        try {
            const result = await this.orm.call("billo.catalog", "get_categories", []);
            this.state.categories = result.categories;
            this.state.canEdit = result.can_edit;
            this.state.error = "";
        } catch (error) {
            this.state.error = errorMessage(error);
        } finally {
            this.state.loading = false;
        }
    }
    depth(category) {
        return (category.complete_name.match(/ \/ /g) || []).length;
    }
    edit(category = null) {
        this.dialog.add(CategoryEditDialog, {
            category: category || undefined,
            categories: this.state.categories,
            onSaved: async () => {
                this.changed = true;
                await this.load();
            },
        });
    }
    remove(category) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Delete category"),
            body: _t("Delete the category “%(name)s”?", { name: category.complete_name }),
            confirmLabel: _t("Delete"),
            confirm: async () => {
                try {
                    await this.orm.call("billo.catalog", "delete_category", [category.id]);
                    this.changed = true;
                    await this.load();
                } catch (error) {
                    this.notification.add(errorMessage(error), { type: "danger" });
                }
            },
            cancel: () => {},
        });
    }
    close() {
        if (this.changed) {
            this.props.onChanged();
        }
        this.props.close();
    }
}
