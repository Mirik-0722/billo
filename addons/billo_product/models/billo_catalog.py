import re

from odoo import api, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import float_compare

from odoo.addons.billo_core.models.billo_request import billo_try_lock, billo_unique_guard

PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
# Printable characters without whitespace. Kept as text: leading zeros and
# GS1 separators must survive.
BARCODE_RE = re.compile(r"^[\x21-\x7e]{1,128}$")

EDITABLE_FIELDS = {
    "name", "barcode", "list_price", "standard_price", "categ_id", "uom_id",
    "billo_mxik_code", "billo_package_code", "default_code", "is_storable", "track_lots",
}


class BilloCatalog(models.AbstractModel):
    """Server API of the Billo product screens.

    All reads and writes run as the current user (ACLs and record rules
    apply). ``sudo()`` is used only to detect barcode collisions with products
    the user cannot see, without returning their data.
    """

    _name = "billo.catalog"
    _description = "Billo product catalog API"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _workspace(self):
        workspace = self.env["billo.workspace"]
        workspace._billo_check_user()
        return workspace

    @api.model
    def _can_see_cost(self):
        return self.env.user.has_group("billo_core.group_billo_cost_viewer")

    @api.model
    def _normalize_barcode(self, barcode):
        if barcode in (None, False):
            return False
        if not isinstance(barcode, str):
            # Numbers would lose leading zeros: the UI always sends text.
            raise ValidationError(self.env._("The barcode must be sent as text."))
        barcode = barcode.strip()
        if not barcode:
            return False
        if not BARCODE_RE.match(barcode):
            raise ValidationError(self.env._(
                "The barcode may contain only letters, digits and symbols, without spaces (max. 128)."
            ))
        return barcode

    @api.model
    def _check_barcode_free(self, barcode, exclude_product=None):
        if not barcode:
            return
        domain = [("barcode", "=", barcode)]
        if exclude_product:
            domain.append(("id", "!=", exclude_product.id))
        Product = self.env["product.product"].with_context(active_test=False)
        visible = Product.search(domain, limit=1)
        if visible:
            raise ValidationError(self.env._(
                "Barcode %(barcode)s is already assigned to %(product)s.",
                barcode=barcode, product=visible.display_name,
            ))
        if Product.sudo().search_count(domain, limit=1):
            raise ValidationError(self.env._(
                "Barcode %(barcode)s is already assigned to a product of another branch.",
                barcode=barcode,
            ))

    @api.model
    def _parse_price(self, value, label):
        if value in (None, False, ""):
            return 0.0
        try:
            value = float(value)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("%(field)s must be a number.", field=label)) from None
        if float_compare(value, 0.0, precision_digits=6) < 0:
            raise ValidationError(self.env._("%(field)s cannot be negative.", field=label))
        return value

    @api.model
    def _check_record(self, model, record_id, label):
        if not record_id:
            return self.env[model]
        try:
            record = self.env[model].browse(int(record_id)).exists()
        except (TypeError, ValueError):
            record = self.env[model]
        if not record:
            raise ValidationError(self.env._("%(field)s does not exist.", field=label))
        record.check_access("read")
        return record

    @api.model
    def _prepare_vals(self, vals, product=None):
        """Validate and convert values sent by the quick form."""
        unknown = set(vals) - EDITABLE_FIELDS
        if unknown:
            raise ValidationError(self.env._("Unknown fields: %s", ", ".join(sorted(unknown))))
        res = {}
        if "name" in vals or not product:
            name = (vals.get("name") or "").strip()
            if not name:
                raise ValidationError(self.env._("The product name is required."))
            res["name"] = name
        if "barcode" in vals:
            res["barcode"] = self._normalize_barcode(vals["barcode"])
        if "default_code" in vals:
            res["default_code"] = (vals["default_code"] or "").strip() or False
        if "list_price" in vals:
            res["list_price"] = self._parse_price(vals["list_price"], self.env._("Sale price"))
        if "standard_price" in vals:
            if not self._can_see_cost():
                raise AccessError(self.env._("You are not allowed to set the product cost."))
            res["standard_price"] = self._parse_price(vals["standard_price"], self.env._("Cost"))
        if vals.get("categ_id"):
            res["categ_id"] = self._check_record("product.category", vals["categ_id"], self.env._("Category")).id
        if vals.get("uom_id"):
            uom = self._check_record("uom.uom", vals["uom_id"], self.env._("Unit of measure"))
            if product and product.uom_id != uom and self.env["stock.move"].search_count(
                [("product_id", "in", product.product_variant_ids.ids)], limit=1
            ):
                raise ValidationError(self.env._(
                    "The unit of measure cannot be changed: the product already has stock moves."
                ))
            res["uom_id"] = uom.id
        for field in ("billo_mxik_code", "billo_package_code"):
            if field in vals:
                res[field] = (vals[field] or "").strip() or False
        if "is_storable" in vals:
            res["is_storable"] = bool(vals["is_storable"])
        if "track_lots" in vals:
            # lots need stock tracking; expiry dates are added by billo_inventory
            res["tracking"] = "lot" if vals["track_lots"] and vals.get("is_storable", True) else "none"
        return res

    @api.model
    def _product_info(self, product, warehouse=None, show_cost=False):
        tmpl = product.product_tmpl_id
        variant = ", ".join(product.product_template_attribute_value_ids.mapped("name"))
        info = {
            "id": product.id,
            "template_id": tmpl.id,
            "name": tmpl.name,
            "display_name": product.display_name,
            "variant": variant,
            "barcode": product.barcode or "",
            "default_code": product.default_code or "",
            "list_price": product.lst_price,
            "categ_id": tmpl.categ_id.id,
            "categ_name": tmpl.categ_id.complete_name or "",
            "uom_id": tmpl.uom_id.id,
            "uom_name": tmpl.uom_id.name,
            "mxik": tmpl.billo_mxik_code or "",
            "package_code": tmpl.billo_package_code or "",
            "is_storable": tmpl.is_storable,
            "track_lots": tmpl.tracking == "lot",
            "active": product.active,
            "variant_count": tmpl.product_variant_count,
        }
        if show_cost:
            info["standard_price"] = product.standard_price
        if warehouse:
            info["qty_available"] = product.qty_available
            info["free_qty"] = product.free_qty
        return info

    # ------------------------------------------------------------------
    # Public API (called from the Billo UI)
    # ------------------------------------------------------------------
    @api.model
    def get_form_options(self):
        self._workspace()
        Template = self.env["product.template"]
        categories = self.env["product.category"].search([], order="complete_name", limit=500)
        uoms = self.env["uom.uom"].search([], order="sequence, id", limit=200)
        default_uom = Template._get_default_uom_id()
        return {
            "categories": [{"id": c.id, "name": c.complete_name} for c in categories],
            "uoms": [{"id": u.id, "name": u.name} for u in uoms],
            "default_uom_id": default_uom.id if default_uom else False,
            "default_categ_id": False,  # category is optional in Odoo 19
            "can_create": Template.has_access("create"),
            "can_write": Template.has_access("write"),
            "can_see_cost": self._can_see_cost(),
            "can_edit_categories": (self.env["product.category"].has_access("create")
                                    and self.env["product.category"].has_access("write")),
            "currency": {
                "id": self.env.company.currency_id.id,
                "symbol": self.env.company.currency_id.symbol,
            },
        }

    @api.model
    def _low_threshold(self):
        # Same setting as the Ombor page (billo_inventory), read by key so
        # billo_product does not depend on that module.
        value = self.env["ir.config_parameter"].sudo().get_param("billo_inventory.low_stock_threshold", "5")
        try:
            return float(value)
        except (TypeError, ValueError):
            return 5.0

    @api.model
    def _warehouse_quantities(self, warehouse):
        """{product_id: on-hand quantity} in the warehouse's internal locations."""
        groups = self.env["stock.quant"]._read_group(
            [("location_id", "child_of", warehouse.view_location_id.id), ("location_id.usage", "=", "internal")],
            ["product_id"], ["quantity:sum"],
        )
        return {product.id: quantity for product, quantity in groups}

    @api.model
    def _low_product_ids(self, warehouse):
        """Active storable products with on hand <= the low-stock threshold."""
        if not warehouse:
            return []
        threshold = self._low_threshold()
        quantities = self._warehouse_quantities(warehouse)
        products = self.env["product.product"].search([("is_storable", "=", True)])
        return [p.id for p in products
                if float_compare(quantities.get(p.id, 0.0), threshold,
                                 precision_rounding=p.uom_id.rounding or 0.01) <= 0]

    @api.model
    def get_summary(self, warehouse_id=False):
        """Numbers of the four KPI cards (Figma "Mahsulotlar")."""
        workspace = self._workspace()
        warehouse = workspace._billo_get_warehouse(warehouse_id, required=False)
        Template = self.env["product.template"]
        return {
            "products": Template.search_count([]),
            "categories": self.env["product.category"].search_count([]),
            "low": len(self._low_product_ids(warehouse)) if warehouse else 0,
            "low_threshold": self._low_threshold(),
            "without_mxik": Template.search_count([("billo_mxik_code", "in", [False, ""])]),
            "has_warehouse": bool(warehouse),
        }

    @api.model
    def search_products(self, query="", category_id=False, archived=False, offset=0,
                        limit=PAGE_SIZE, warehouse_id=False, only_low=False):
        workspace = self._workspace()
        try:
            offset = max(0, int(offset or 0))
            limit = max(1, min(int(limit or PAGE_SIZE), MAX_PAGE_SIZE))
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid pagination.")) from None
        warehouse = workspace._billo_get_warehouse(warehouse_id, required=False)

        Product = self.env["product.product"].with_context(active_test=False)
        if warehouse:
            Product = Product.with_context(warehouse_id=warehouse.id)
        domain = [("active", "=", not archived)]
        query = (query or "").strip()
        exact = Product.browse()
        if query:
            exact = Product.search(domain + [("barcode", "=", query)], limit=1)
            domain += ["|", "|", ("barcode", "=", query), ("default_code", "=ilike", query),
                       ("name", "ilike", query)]
        if category_id:
            categ = self._check_record("product.category", category_id, self.env._("Category"))
            domain.append(("categ_id", "child_of", categ.id))
        if only_low and not archived:
            domain.append(("id", "in", self._low_product_ids(warehouse)))

        total = Product.search_count(domain)
        products = Product.search(domain, offset=offset, limit=limit, order="name, id")
        if exact and offset == 0:
            products = exact | (products - exact)
        show_cost = self._can_see_cost()
        return {
            "records": [self._product_info(p, warehouse, show_cost) for p in products],
            "total": total,
            "low_threshold": self._low_threshold(),
            "offset": offset,
            "limit": limit,
            "exact_id": exact.id or False,
        }

    @api.model
    def get_product(self, product_id, warehouse_id=False):
        workspace = self._workspace()
        warehouse = workspace._billo_get_warehouse(warehouse_id, required=False)
        product = self._check_record("product.product", product_id, self.env._("Product"))
        if warehouse:
            product = product.with_context(warehouse_id=warehouse.id)
        return self._product_info(product, warehouse, self._can_see_cost())

    @api.model
    def quick_create(self, vals, request_key=None):
        """Create a product from the quick form.

        Safe to repeat: the same ``request_key`` returns the product created
        by the first call, and a barcode can never be stored twice (also for
        concurrent requests, see ``billo_unique_guard``).
        """
        self._workspace()
        Request = self.env["billo.request"]
        previous = Request._billo_lookup(request_key, "product.quick_create")
        if previous is not None:
            product = previous[:1]
            return {
                "product": self._product_info(product, show_cost=self._can_see_cost()) if product else False,
                "duplicate_request": True,
            }
        Template = self.env["product.template"]
        if not Template.has_access("create"):
            raise AccessError(self.env._("You are not allowed to create products."))

        values = self._prepare_vals(dict(vals or {}))
        if values.get("barcode"):
            billo_try_lock(self.env, f"billo.barcode:{values['barcode']}")
        self._check_barcode_free(values.get("barcode"))

        reservation = Request._billo_begin(request_key, "product.quick_create", "product.product")
        with billo_unique_guard(self.env):
            product = self._create_from_values(values)
        reservation._billo_done(product)
        return {"product": self._product_info(product, show_cost=self._can_see_cost()),
                "duplicate_request": False}

    @api.model
    def _create_from_values(self, values):
        """Create a storable, sellable product from validated values."""
        values = dict(values)
        Template = self.env["product.template"]
        values.setdefault("type", "consu")
        values.setdefault("is_storable", True)
        values.setdefault("sale_ok", True)
        if "available_in_pos" in Template._fields:
            values.setdefault("available_in_pos", True)
        standard_price = values.pop("standard_price", None)
        product = Template.create(values).product_variant_id
        if standard_price is not None:
            product.with_company(self.env.company).standard_price = standard_price
        return product

    @api.model
    def _write_values(self, product, values):
        """Write validated values: variant fields on the variant, the rest on the template."""
        values = dict(values)
        variant_vals = {k: values.pop(k) for k in ("barcode", "default_code") if k in values}
        standard_price = values.pop("standard_price", None)
        if values:
            product.product_tmpl_id.write(values)
        if variant_vals:
            # Barcode belongs to the variant, never to the template.
            product.write(variant_vals)
        if standard_price is not None:
            product.with_company(self.env.company).standard_price = standard_price

    @api.model
    def update_product(self, product_id, vals):
        self._workspace()
        product = self._check_record("product.product", product_id, self.env._("Product"))
        template = product.product_tmpl_id
        values = self._prepare_vals(dict(vals or {}), product=template)
        if values.get("barcode"):
            billo_try_lock(self.env, f"billo.barcode:{values['barcode']}")
            self._check_barcode_free(values["barcode"], exclude_product=product)
        with billo_unique_guard(self.env):
            self._write_values(product, values)
        return self._product_info(product, show_cost=self._can_see_cost())

    @api.model
    def set_active(self, product_ids, active):
        self._workspace()
        if not isinstance(product_ids, list) or not product_ids:
            raise ValidationError(self.env._("Select at least one product."))
        products = self.env["product.product"].with_context(active_test=False).browse(
            [int(pid) for pid in product_ids]
        ).exists()
        products.check_access("write")
        # Single-variant products are (un)archived with their template so they
        # disappear from every screen; the variant itself is written too
        # because Odoo does not reactivate variants when a template is restored.
        single = products.filtered(
            lambda p: len(p.product_tmpl_id.with_context(active_test=False).product_variant_ids) <= 1)
        single.product_tmpl_id.write({"active": bool(active)})
        products.write({"active": bool(active)})
        return True
