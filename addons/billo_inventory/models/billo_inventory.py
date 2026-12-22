import datetime

from markupsafe import Markup, escape

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare, float_is_zero, html2plaintext

from odoo.addons.billo_core.models.billo_request import billo_unique_guard

PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_LINES = 500
DOCUMENT_KINDS = ("all", "incoming", "outgoing", "internal")
LOT_FILTERS = ("all", "near", "expired")
NEAR_EXPIRY_DAYS = 30


class BilloInventory(models.AbstractModel):
    """Server API of the Billo warehouse screens.

    Quantities only change through stock moves (receipts, inventory
    adjustments), never by writing stock.quant directly.
    """

    _name = "billo.inventory"
    _description = "Billo inventory API"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _warehouse(self, warehouse_id):
        workspace = self.env["billo.workspace"]
        workspace._billo_check_user()
        return workspace._billo_get_warehouse(warehouse_id)

    @api.model
    def _check_stock_user(self):
        if not self.env.user.has_group("stock.group_stock_user"):
            raise AccessError(self.env._("You are not allowed to manage the warehouse."))

    @api.model
    def _paging(self, offset, limit):
        try:
            return max(0, int(offset or 0)), max(1, min(int(limit or PAGE_SIZE), MAX_PAGE_SIZE))
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid pagination.")) from None

    @api.model
    def _low_threshold(self):
        value = self.env["ir.config_parameter"].sudo().get_param("billo_inventory.low_stock_threshold", "5")
        try:
            return float(value)
        except ValueError:
            return 5.0

    @api.model
    def _product_domain(self, query):
        query = (query or "").strip()
        if not query:
            return []
        return ["|", "|", ("barcode", "=", query), ("default_code", "=ilike", query), ("name", "ilike", query)]

    @api.model
    def _parse_lines(self, lines):
        """Validate ``[{product_id, qty}]`` and merge repeated products."""
        merged = {}
        for product, qty, _lot, _expiry in self._parse_lot_lines(lines, lots=False):
            merged[product] = merged.get(product, 0.0) + qty
        return list(merged.items())

    @api.model
    def _parse_lot_lines(self, lines, lots=True):
        """Validate ``[{product_id, qty, lot_name?, expiration_date?}]``.

        Returns ``[(product, qty, lot_name, expiration_date)]`` merged by
        product and lot. A product tracked by lots needs a lot number, and an
        expiry date when the product uses expiry dates.
        """
        if not isinstance(lines, list) or not lines:
            raise ValidationError(self.env._("Add at least one product."))
        if len(lines) > MAX_LINES:
            raise ValidationError(self.env._("Too many lines in one document (max. %s).", MAX_LINES))
        merged = {}
        for line in lines:
            if not isinstance(line, dict):
                raise ValidationError(self.env._("Invalid document line."))
            try:
                product_id = int(line.get("product_id"))
                qty = float(line.get("qty"))
            except (TypeError, ValueError):
                raise ValidationError(self.env._("Invalid product or quantity.")) from None
            lot_name = (line.get("lot_name") or "").strip() if lots else ""
            if len(lot_name) > 64:
                raise ValidationError(self.env._("The lot number is too long (max. 64 characters)."))
            expiry = False
            if lots and line.get("expiration_date"):
                try:
                    expiry = fields.Date.to_date(line["expiration_date"])
                except (TypeError, ValueError):
                    raise ValidationError(self.env._("Invalid expiry date.")) from None
            key = (product_id, lot_name)
            if key in merged:
                merged[key][0] += qty
                merged[key][1] = merged[key][1] or expiry
            else:
                merged[key] = [qty, expiry]
        products = self.env["product.product"].browse({pid for pid, _lot in merged}).exists()
        if len(products) != len({pid for pid, _lot in merged}):
            raise ValidationError(self.env._("Some products do not exist anymore."))
        products.check_access("read")
        result = []
        for (product_id, lot_name), (qty, expiry) in merged.items():
            product = products.browse(product_id)
            rounding = product.uom_id.rounding
            if float_compare(qty, 0.0, precision_rounding=rounding) <= 0:
                raise ValidationError(self.env._(
                    "The quantity of %(product)s must be greater than zero.", product=product.display_name))
            if not product.is_storable:
                raise ValidationError(self.env._(
                    "%(product)s is not tracked in stock. Enable \"Track stock quantity\" first.",
                    product=product.display_name))
            if lots:
                if product.tracking == "serial":
                    raise ValidationError(self.env._(
                        "%(product)s is tracked by serial numbers: Billo works with lots only.",
                        product=product.display_name))
                if product.tracking == "lot":
                    if not lot_name:
                        raise ValidationError(self.env._(
                            "Enter the lot number of %(product)s.", product=product.display_name))
                    if product.use_expiration_date and not expiry:
                        raise ValidationError(self.env._(
                            "Enter the expiry date of %(product)s, lot %(lot)s.",
                            product=product.display_name, lot=lot_name))
                else:
                    lot_name, expiry = "", False
            result.append((product, qty, lot_name, expiry))
        return result

    @api.model
    def _get_or_create_lot(self, product, lot_name, expiry, company):
        """Existing lot of the product (shared or of ``company``) or a new one."""
        Lot = self.env["stock.lot"].sudo().with_context(skip_preprocess_gs1=True)
        lot = Lot.search([
            ("product_id", "=", product.id), ("name", "=", lot_name),
            ("company_id", "in", [company.id, False]),
        ], limit=1)
        if lot:
            if expiry and lot.expiration_date and lot.expiration_date.date() != expiry:
                raise ValidationError(self.env._(
                    "Lot %(lot)s of %(product)s already exists with the expiry date %(date)s.",
                    lot=lot_name, product=product.display_name,
                    date=fields.Date.to_string(lot.expiration_date.date())))
            if expiry and not lot.expiration_date:
                lot.expiration_date = datetime.datetime.combine(expiry, datetime.time(23, 59, 59))
            return lot
        # like Odoo: a lot of a shared product is shared, so it can travel between legal entities
        vals = {"product_id": product.id, "name": lot_name, "company_id": product.company_id.id}
        if expiry:
            # expires at the end of the day (stored as UTC; fine for the date comparison)
            vals["expiration_date"] = datetime.datetime.combine(expiry, datetime.time(23, 59, 59))
        return Lot.create(vals)

    @api.model
    def _note_html(self, note):
        note = (note or "").strip()
        if not note:
            return False
        return Markup("<p>%s</p>") % escape(note[:2000])

    @api.model
    def _picking_info(self, picking):
        return {
            "id": picking.id,
            "name": picking.name,
            "kind": picking.picking_type_code,
            "kind_label": picking.picking_type_id.name,
            "state": picking.state,
            "state_label": dict(picking._fields["state"]._description_selection(self.env)).get(picking.state),
            "partner": picking.partner_id.display_name or "",
            "user": picking.user_id.name or "",
            "scheduled_date": fields.Datetime.to_string(picking.scheduled_date),
            "date_done": fields.Datetime.to_string(picking.date_done) if picking.date_done else False,
            "origin": picking.origin or "",
            "note": html2plaintext(picking.note or "").strip() if picking.note else "",
            "company": picking.company_id.name,
        }

    # ------------------------------------------------------------------
    # Read API
    # ------------------------------------------------------------------
    @api.model
    def get_options(self, warehouse_id):
        warehouse = self._warehouse(warehouse_id)
        user = self.env.user
        return {
            "warehouse": {"id": warehouse.id, "name": warehouse.name, "company": warehouse.company_id.name},
            "can_receive": user.has_group("stock.group_stock_user") and bool(warehouse.in_type_id),
            "can_adjust": user.has_group("stock.group_stock_manager"),
            "can_transfer": user.has_group("stock.group_stock_user"),
            "is_accountant": user.has_group("billo_core.group_billo_accountant"),
            "low_threshold": self._low_threshold(),
        }

    @api.model
    def get_summary(self, warehouse_id):
        """Numbers of the four KPI cards of the Ombor page (Figma 3:495)."""
        warehouse = self._warehouse(warehouse_id)
        groups = self.env["stock.quant"]._read_group(
            [("location_id", "child_of", warehouse.view_location_id.id), ("location_id.usage", "=", "internal")],
            ["product_id"], ["quantity:sum", "reserved_quantity:sum"],
        )
        threshold = self._low_threshold()
        total = low = 0.0
        for product, quantity, reserved in groups:
            rounding = product.uom_id.rounding
            if float_is_zero(quantity, precision_rounding=rounding) and float_is_zero(reserved, precision_rounding=rounding):
                continue
            total += quantity
            if float_compare(quantity - reserved, threshold, precision_rounding=rounding) <= 0:
                low += 1
        month_start = fields.Datetime.to_string(
            fields.Datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0))
        receipts = self.env["stock.picking"].search_count([
            ("picking_type_id.warehouse_id", "=", warehouse.id),
            ("picking_type_code", "=", "incoming"),
            ("state", "=", "done"),
            ("date_done", ">=", month_start),
        ])
        warehouses = self.env["stock.warehouse"].search_count([("company_id", "in", self.env.companies.ids)])
        return {
            "warehouses": warehouses,
            "branches": len(self.env.companies),
            "total_qty": total,
            "low": int(low),
            "low_threshold": threshold,
            "receipts_month": receipts,
        }

    @api.model
    def get_stock(self, warehouse_id, query="", only_low=False, offset=0, limit=PAGE_SIZE):
        """Stock of one warehouse grouped by product (all internal locations)."""
        warehouse = self._warehouse(warehouse_id)
        offset, limit = self._paging(offset, limit)
        domain = [
            ("location_id", "child_of", warehouse.view_location_id.id),
            ("location_id.usage", "=", "internal"),
        ]
        product_domain = self._product_domain(query)
        if product_domain:
            products = self.env["product.product"].with_context(active_test=False).search(product_domain)
            domain.append(("product_id", "in", products.ids))
        groups = self.env["stock.quant"]._read_group(
            domain, ["product_id"], ["quantity:sum", "reserved_quantity:sum"],
        )
        threshold = self._low_threshold()
        rows = []
        for product, quantity, reserved in groups:
            rounding = product.uom_id.rounding
            free = quantity - reserved
            if only_low and float_compare(free, threshold, precision_rounding=rounding) > 0:
                continue
            if not only_low and float_is_zero(quantity, precision_rounding=rounding) \
                    and float_is_zero(reserved, precision_rounding=rounding):
                continue
            rows.append({
                "product_id": product.id,
                "name": product.display_name,
                "barcode": product.barcode or "",
                "uom": product.uom_id.name,
                "on_hand": quantity,
                "reserved": reserved,
                "free": free,
                "low": float_compare(free, threshold, precision_rounding=rounding) <= 0,
            })
        rows.sort(key=lambda r: (r["name"] or "").lower())
        return {
            "records": rows[offset:offset + limit],
            "total": len(rows),
            "offset": offset,
            "limit": limit,
            "low_threshold": threshold,
        }

    @api.model
    def get_documents(self, warehouse_id, kind="all", offset=0, limit=PAGE_SIZE):
        warehouse = self._warehouse(warehouse_id)
        offset, limit = self._paging(offset, limit)
        if kind not in DOCUMENT_KINDS:
            raise ValidationError(self.env._("Unknown document type."))
        domain = [("picking_type_id.warehouse_id", "=", warehouse.id)]
        if kind != "all":
            domain.append(("picking_type_code", "=", kind))
        Picking = self.env["stock.picking"]
        total = Picking.search_count(domain)
        pickings = Picking.search(domain, offset=offset, limit=limit, order="id desc")
        return {
            "records": [self._picking_info(p) for p in pickings],
            "total": total,
            "offset": offset,
            "limit": limit,
        }

    @api.model
    def get_document(self, picking_id):
        """One stock document with its lines, for the Billo document dialog."""
        self.env["billo.workspace"]._billo_check_user()
        try:
            picking_id = int(picking_id)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid document.")) from None
        picking = self.env["stock.picking"].search(
            [("id", "=", picking_id), ("company_id", "in", self.env.companies.ids)])
        if not picking:
            raise AccessError(self.env._("This document is not available."))
        info = self._picking_info(picking)
        info.update({
            "warehouse": picking.picking_type_id.warehouse_id.name or "",
            "location_from": picking.location_id.display_name or "",
            "location_to": picking.location_dest_id.display_name or "",
            "lines": [{
                "id": move.id,
                "product": move.product_id.display_name,
                "barcode": move.product_id.barcode or "",
                "demand": move.product_uom_qty,
                "quantity": move.quantity,
                "uom": move.product_uom.name or "",
            } for move in picking.move_ids],
        })
        return info

    @api.model
    def get_adjustments(self, warehouse_id, offset=0, limit=PAGE_SIZE):
        """Inventory adjustment history (opening balances, counts, write-offs)."""
        warehouse = self._warehouse(warehouse_id)
        offset, limit = self._paging(offset, limit)
        view = warehouse.view_location_id
        domain = [
            ("is_inventory", "=", True),
            ("state", "=", "done"),
            "|", ("location_id", "child_of", view.id), ("location_dest_id", "child_of", view.id),
        ]
        Move = self.env["stock.move"]
        total = Move.search_count(domain)
        moves = Move.search(domain, offset=offset, limit=limit, order="date desc, id desc")
        records = []
        for move in moves:
            incoming = move.location_dest_id.parent_path.startswith(view.parent_path)
            records.append({
                "id": move.id,
                "date": fields.Datetime.to_string(move.date),
                "product": move.product_id.display_name,
                "qty": move.quantity if incoming else -move.quantity,
                "uom": move.product_uom.name,
                "reference": move.reference or "",
                "reason": move.inventory_name or "",
                "user": move.write_uid.name or "",
            })
        return {"records": records, "total": total, "offset": offset, "limit": limit}

    @api.model
    def get_lots(self, warehouse_id, lot_filter="all", query="", offset=0, limit=PAGE_SIZE):
        """Lots in stock of one warehouse with expiry state (FEFO order)."""
        warehouse = self._warehouse(warehouse_id)
        offset, limit = self._paging(offset, limit)
        if lot_filter not in LOT_FILTERS:
            raise ValidationError(self.env._("Unknown filter."))
        domain = [
            ("location_id", "child_of", warehouse.view_location_id.id),
            ("location_id.usage", "=", "internal"),
            ("lot_id", "!=", False),
        ]
        product_domain = self._product_domain(query)
        if product_domain:
            products = self.env["product.product"].with_context(active_test=False).search(product_domain)
            domain.append(("product_id", "in", products.ids))
        groups = self.env["stock.quant"]._read_group(domain, ["product_id", "lot_id"], ["quantity:sum"])
        now = fields.Datetime.now()
        rows = []
        for product, lot, quantity in groups:
            if float_compare(quantity, 0.0, precision_rounding=product.uom_id.rounding) <= 0:
                continue
            expiry = lot.expiration_date
            # "near" from the product alert or, at the latest, 30 days before the expiry
            alerts = [d for d in (lot.alert_date, expiry and expiry - datetime.timedelta(days=NEAR_EXPIRY_DAYS)) if d]
            alert = min(alerts) if alerts else False
            status = "ok"
            if expiry and expiry <= now:
                status = "expired"
            elif alert and alert <= now:
                status = "near"
            if lot_filter == "expired" and status != "expired":
                continue
            if lot_filter == "near" and status != "near":
                continue
            rows.append({
                "id": lot.id,
                "product": product.display_name,
                "barcode": product.barcode or "",
                "lot": lot.name,
                "expiration_date": fields.Date.to_string(expiry.date()) if expiry else False,
                "days_left": (expiry.date() - now.date()).days if expiry else False,
                "qty": quantity,
                "uom": product.uom_id.name,
                "status": status,
            })
        rows.sort(key=lambda r: (r["expiration_date"] or "9999", r["product"].lower()))
        return {"records": rows[offset:offset + limit], "total": len(rows), "offset": offset, "limit": limit}

    # ------------------------------------------------------------------
    # Write API
    # ------------------------------------------------------------------
    @api.model
    def create_receipt(self, warehouse_id, lines, partner_id=False, note="", request_key=None, validate=True):
        """Create (and validate) a receipt for ``warehouse_id``.

        Idempotent with ``request_key``: the same key returns the document
        created by the first call.
        """
        warehouse = self._warehouse(warehouse_id)
        self._check_stock_user()
        Request = self.env["billo.request"]
        previous = Request._billo_lookup(request_key, "inventory.receipt")
        if previous is not None:
            return dict(self._picking_info(previous[:1]), duplicate_request=True) if previous else {}

        parsed = self._parse_lot_lines(lines)
        picking_type = warehouse.in_type_id
        if not picking_type:
            raise UserError(self.env._("The warehouse %s has no receipt operation type.", warehouse.name))
        partner = self.env["res.partner"]
        if partner_id:
            partner = self.env["res.partner"].browse(int(partner_id)).exists()
            if not partner:
                raise ValidationError(self.env._("The partner does not exist."))
            partner.check_access("read")

        src = picking_type.default_location_src_id or self.env.ref("stock.stock_location_suppliers")
        dest = picking_type.default_location_dest_id or warehouse.lot_stock_id
        company = warehouse.company_id
        reservation = Request._billo_begin(request_key, "inventory.receipt", "stock.picking")
        by_product = {}
        for product, qty, lot_name, expiry in parsed:
            by_product.setdefault(product, []).append((qty, lot_name, expiry))
        Picking = self.env["stock.picking"].with_company(company)
        with billo_unique_guard(self.env):
            picking = Picking.create({
                "picking_type_id": picking_type.id,
                "location_id": src.id,
                "location_dest_id": dest.id,
                "partner_id": partner.id,
                "user_id": self.env.user.id,
                "origin": "Billo",
                "note": self._note_html(note),
                "company_id": company.id,
                "move_ids": [
                    Command.create({
                        "product_id": product.id,
                        "product_uom_qty": sum(q for q, _l, _e in items),
                        "product_uom": product.uom_id.id,
                        "location_id": src.id,
                        "location_dest_id": dest.id,
                        "company_id": company.id,
                    })
                    for product, items in by_product.items()
                ],
            })
        picking.action_confirm()
        for move in picking.move_ids:
            items = by_product[move.product_id]
            move.move_line_ids.unlink()
            self.env["stock.move.line"].create([{
                "move_id": move.id,
                "picking_id": picking.id,
                "product_id": move.product_id.id,
                "product_uom_id": move.product_uom.id,
                "location_id": src.id,
                "location_dest_id": dest.id,
                "quantity": qty,
                "lot_id": self._get_or_create_lot(move.product_id, lot_name, expiry, company).id if lot_name else False,
                "company_id": company.id,
            } for qty, lot_name, expiry in items])
            move.picked = True
        if validate:
            # an expired lot may be received (it shows as expired and cannot be sold)
            result = picking.with_context(skip_expired=True).button_validate()
            if result is not True:
                raise UserError(self.env._(
                    "The receipt needs extra confirmation. Open it in Inventory to finish it."))
        reservation._billo_done(picking)
        info = self._picking_info(picking)
        info["needs_lots"] = False
        info["duplicate_request"] = False
        return info

    @api.model
    def set_initial_stock(self, warehouse_id, lines, reason="", request_key=None):
        """Opening balance through an inventory adjustment.

        Allowed only for products without any done stock move in this
        warehouse: later arrivals must use receipts, so a quantity can never
        be entered twice (once as opening balance and once as a receipt).
        """
        warehouse = self._warehouse(warehouse_id)
        if not self.env.user.has_group("stock.group_stock_manager"):
            raise AccessError(self.env._("Only inventory managers can enter opening balances."))
        Request = self.env["billo.request"]
        previous = Request._billo_lookup(request_key, "inventory.initial")
        if previous is not None:
            return {"quant_ids": previous.ids, "duplicate_request": True}

        parsed = self._parse_lot_lines(lines)
        view = warehouse.view_location_id
        Move = self.env["stock.move"]
        for product in {p for p, _q, _l, _e in parsed}:
            if Move.search_count([
                ("product_id", "=", product.id),
                ("state", "=", "done"),
                "|", ("location_id", "child_of", view.id), ("location_dest_id", "child_of", view.id),
            ], limit=1):
                raise ValidationError(self.env._(
                    "%(product)s already has stock history in %(warehouse)s. "
                    "Use a receipt or a physical inventory count instead.",
                    product=product.display_name, warehouse=warehouse.name))

        reason = (reason or "").strip() or self.env._("Opening balance")
        reservation = Request._billo_begin(request_key, "inventory.initial", "stock.quant")
        Quant = self.env["stock.quant"].with_company(warehouse.company_id).with_context(inventory_mode=True)
        quants = Quant.browse()
        for product, qty, lot_name, expiry in parsed:
            lot = self._get_or_create_lot(product, lot_name, expiry, warehouse.company_id) if lot_name else False
            quants |= Quant.create({
                "product_id": product.id,
                "location_id": warehouse.lot_stock_id.id,
                "lot_id": lot.id if lot else False,
                "inventory_quantity": qty,
            })
        quants.with_context(inventory_name=reason[:200]).action_apply_inventory()
        reservation._billo_done(quants)
        return {"quant_ids": quants.ids, "duplicate_request": False}
