from odoo import api, models
from odoo.exceptions import AccessError, ValidationError


class BilloCatalog(models.AbstractModel):
    """Product categories, managed inside Billo (list, add, rename, move, delete)."""

    _inherit = "billo.catalog"

    @api.model
    def _category_info(self, categ):
        # All branches: a category used by another branch must not be deleted.
        Template = self.env["product.template"].sudo().with_context(active_test=False)
        return {
            "id": categ.id,
            "name": categ.name,
            "complete_name": categ.complete_name,
            "parent_id": categ.parent_id.id or False,
            "product_count": Template.search_count([("categ_id", "=", categ.id)]),
            "child_count": len(categ.child_id),
        }

    @api.model
    def get_categories(self):
        self._workspace()
        Category = self.env["product.category"]
        categories = Category.search([], order="complete_name", limit=1000)
        return {
            "categories": [self._category_info(c) for c in categories],
            "can_edit": Category.has_access("create") and Category.has_access("write"),
        }

    @api.model
    def save_category(self, category_id, name, parent_id=False):
        """Create (``category_id`` false) or update a category."""
        self._workspace()
        Category = self.env["product.category"]
        if not (Category.has_access("create") and Category.has_access("write")):
            raise AccessError(self.env._("You are not allowed to change categories."))
        name = (name or "").strip()
        if not name:
            raise ValidationError(self.env._("Enter the category name."))
        if len(name) > 100:
            raise ValidationError(self.env._("The category name is too long."))
        parent = self._check_record("product.category", parent_id, self.env._("Parent category"))
        category = self._check_record("product.category", category_id, self.env._("Category"))
        if category and parent and (parent == category or parent.parent_path.startswith(category.parent_path)):
            raise ValidationError(self.env._("A category cannot be placed inside itself."))
        duplicate = Category.search([
            ("name", "=ilike", name), ("parent_id", "=", parent.id or False), ("id", "!=", category.id or 0),
        ], limit=1)
        if duplicate:
            raise ValidationError(self.env._("The category “%s” already exists here.", duplicate.complete_name))
        values = {"name": name, "parent_id": parent.id or False}
        if category:
            category.write(values)
        else:
            category = Category.create(values)
        return self._category_info(category)

    @api.model
    def delete_category(self, category_id):
        """Delete an empty category (no products, no sub-categories)."""
        self._workspace()
        category = self._check_record("product.category", category_id, self.env._("Category"))
        if not category:
            raise ValidationError(self.env._("Category does not exist."))
        info = self._category_info(category)
        if info["product_count"]:
            raise ValidationError(self.env._(
                "The category has %s products. Move them to another category first.", info["product_count"]))
        if info["child_count"]:
            raise ValidationError(self.env._("The category has sub-categories. Delete or move them first."))
        if not category.has_access("unlink"):
            raise AccessError(self.env._("You are not allowed to change categories."))
        category.unlink()
        return True
