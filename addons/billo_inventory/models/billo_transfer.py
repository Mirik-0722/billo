"""Transfers between branches (B04).

* Same legal entity (STIR): internal transfer through the company transit
  location: shipped goods are "in transit" until the destination receives
  them.
* Another legal entity: the same document flow, but the accountant approves
  it before shipping (sale / purchase documents between the companies are
  made by the accountant). Goods travel through the inter-company transit
  location.

Partial receipt keeps the rest in transit (a backorder). Closing with a
shortage leaves the missing quantity in transit as a shortage that the
accountant writes off or claims: it is never silently lost.
"""

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import float_compare, float_is_zero, float_round

from odoo.addons.billo_core.models.billo_request import billo_unique_guard

PAGE_SIZE = 50


class BilloTransfer(models.Model):
    _name = "billo.transfer"
    _description = "Billo transfer between branches"
    _order = "id desc"

    name = fields.Char(required=True, readonly=True, default="/", copy=False)
    kind = fields.Selection([("internal", "Same legal entity"), ("intercompany", "Another legal entity")],
                            required=True, readonly=True)
    state = fields.Selection([
        ("to_approve", "Waiting for the accountant"),
        ("approved", "Ready to ship"),
        ("shipped", "In transit"),
        ("done", "Received"),
        ("cancel", "Cancelled"),
    ], required=True, default="approved", readonly=True)
    source_warehouse_id = fields.Many2one("stock.warehouse", required=True, readonly=True, index=True)
    dest_warehouse_id = fields.Many2one("stock.warehouse", required=True, readonly=True, index=True)
    source_company_id = fields.Many2one(related="source_warehouse_id.company_id", store=True, string="Source company")
    dest_company_id = fields.Many2one(related="dest_warehouse_id.company_id", store=True, string="Destination company")
    transit_location_id = fields.Many2one("stock.location", readonly=True)
    line_ids = fields.One2many("billo.transfer.line", "transfer_id", readonly=True)
    out_picking_id = fields.Many2one("stock.picking", readonly=True)
    in_picking_ids = fields.Many2many("stock.picking", "billo_transfer_in_picking_rel", readonly=True)
    note = fields.Text(readonly=True)
    approved_by = fields.Many2one("res.users", readonly=True)
    approved_at = fields.Datetime(readonly=True)
    shipped_by = fields.Many2one("res.users", readonly=True)
    shipped_at = fields.Datetime(readonly=True)
    received_by = fields.Many2one("res.users", readonly=True)
    received_at = fields.Datetime(readonly=True)
    has_shortage = fields.Boolean(readonly=True)

    _different_warehouses = models.Constraint(
        "CHECK (source_warehouse_id <> dest_warehouse_id)",
        "The source and the destination must be different warehouses.",
    )


class BilloTransferLine(models.Model):
    _name = "billo.transfer.line"
    _description = "Billo transfer line"
    _order = "id"

    transfer_id = fields.Many2one("billo.transfer", required=True, ondelete="cascade", index=True)
    product_id = fields.Many2one("product.product", required=True)
    qty = fields.Float("Requested", required=True, digits="Product Unit")
    qty_shipped = fields.Float("Shipped", digits="Product Unit", readonly=True)
    qty_received = fields.Float("Received", digits="Product Unit", readonly=True)
    qty_shortage = fields.Float("Shortage", digits="Product Unit", readonly=True)


class BilloInventoryTransfers(models.AbstractModel):
    _inherit = "billo.inventory"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _transfer(self, transfer_id):
        try:
            transfer = self.env["billo.transfer"].sudo().browse(int(transfer_id)).exists()
        except (TypeError, ValueError):
            transfer = False
        if not transfer:
            raise AccessError(self.env._("This transfer is not available."))
        return transfer

    @api.model
    def _can_see_transfer(self, transfer):
        """The user works in the source or the destination warehouse, or approves it."""
        workspace = self.env["billo.workspace"]
        for warehouse in (transfer.source_warehouse_id, transfer.dest_warehouse_id):
            try:
                workspace._billo_get_warehouse(warehouse.id)
                return True
            except (AccessError, UserError, ValidationError):
                continue
        return self._is_accountant() and transfer.source_company_id in self.env.user.company_ids

    @api.model
    def _is_accountant(self):
        return self.env.user.has_group("billo_core.group_billo_accountant")

    @api.model
    def _transit_location(self, source, dest):
        if source.company_id == dest.company_id:
            location = source.company_id.internal_transit_location_id
            if not location:
                raise UserError(self.env._("The company %s has no transit location.", source.company_id.name))
            return location
        location = self.env.ref("stock.stock_location_inter_company").sudo()
        if not location.active:
            location.active = True
        return location

    @api.model
    def _transfer_info(self, transfer, details=False):
        state_labels = dict(transfer._fields["state"]._description_selection(self.env))
        info = {
            "id": transfer.id,
            "name": transfer.name,
            "kind": transfer.kind,
            "state": transfer.state,
            "state_label": state_labels.get(transfer.state),
            "source": transfer.source_warehouse_id.name,
            "source_company": transfer.source_company_id.name,
            "source_warehouse_id": transfer.source_warehouse_id.id,
            "dest": transfer.dest_warehouse_id.name,
            "dest_company": transfer.dest_company_id.name,
            "dest_warehouse_id": transfer.dest_warehouse_id.id,
            "date": fields.Datetime.to_string(transfer.create_date),
            "user": transfer.create_uid.name or "",
            "has_shortage": transfer.has_shortage,
            "qty": sum(transfer.line_ids.mapped("qty")),
        }
        if details:
            workspace = self.env["billo.workspace"]

            def works_in(warehouse):
                try:
                    workspace._billo_get_warehouse(warehouse.id)
                    return self.env.user.has_group("stock.group_stock_user")
                except (AccessError, UserError, ValidationError):
                    return False

            info.update({
                "note": transfer.note or "",
                "approved_by": transfer.approved_by.name or "",
                "shipped_by": transfer.shipped_by.name or "",
                "received_by": transfer.received_by.name or "",
                "documents": [p.name for p in transfer.out_picking_id | transfer.in_picking_ids],
                "can_approve": transfer.state == "to_approve" and self._is_accountant()
                               and transfer.source_company_id in self.env.user.company_ids,
                "can_ship": transfer.state == "approved" and works_in(transfer.source_warehouse_id),
                "can_receive": transfer.state == "shipped" and works_in(transfer.dest_warehouse_id),
                "can_cancel": transfer.state in ("to_approve", "approved") and (
                    works_in(transfer.source_warehouse_id) or self._is_accountant()),
                "lines": [{
                    "id": line.id,
                    "product": line.product_id.display_name,
                    "barcode": line.product_id.barcode or "",
                    "uom": line.product_id.uom_id.name,
                    "qty": line.qty,
                    "shipped": line.qty_shipped,
                    "received": line.qty_received,
                    "shortage": line.qty_shortage,
                    "in_transit": max(line.qty_shipped - line.qty_received - line.qty_shortage, 0.0),
                    "lots": ", ".join(sorted(set(transfer.out_picking_id.move_line_ids.filtered(
                        lambda ml, p=line.product_id: ml.product_id == p and ml.lot_id).mapped("lot_id.name")))),
                } for line in transfer.line_ids],
            })
        return info

    # ------------------------------------------------------------------
    # Read API
    # ------------------------------------------------------------------
    @api.model
    def get_transfer_targets(self, warehouse_id):
        """Warehouses of the network the goods can go to (names only)."""
        warehouse = self._warehouse(warehouse_id)
        targets = self.env["stock.warehouse"].sudo().search([("id", "!=", warehouse.id)], order="company_id, name")
        return [{
            "id": target.id,
            "name": target.name,
            "company": target.company_id.name,
            "intercompany": target.company_id != warehouse.company_id,
        } for target in targets]

    @api.model
    def get_transfers(self, warehouse_id, offset=0, limit=PAGE_SIZE):
        warehouse = self._warehouse(warehouse_id)
        offset, limit = self._paging(offset, limit)
        domain = ["|", ("source_warehouse_id", "=", warehouse.id), ("dest_warehouse_id", "=", warehouse.id)]
        Transfer = self.env["billo.transfer"].sudo()
        transfers = Transfer.search(domain, offset=offset, limit=limit)
        return {
            "records": [dict(self._transfer_info(t), direction="out" if t.source_warehouse_id == warehouse else "in")
                        for t in transfers],
            "total": Transfer.search_count(domain),
            "offset": offset,
            "limit": limit,
        }

    @api.model
    def get_transfers_to_approve(self):
        """Inter-company transfers waiting for the accountant."""
        self.env["billo.workspace"]._billo_check_user()
        if not self._is_accountant():
            raise AccessError(self.env._("Only the accountant approves transfers between legal entities."))
        transfers = self.env["billo.transfer"].sudo().search([
            ("state", "=", "to_approve"), ("source_company_id", "in", self.env.user.company_ids.ids)])
        return [self._transfer_info(t) for t in transfers]

    @api.model
    def get_transfer(self, transfer_id):
        self.env["billo.workspace"]._billo_check_user()
        transfer = self._transfer(transfer_id)
        if not self._can_see_transfer(transfer):
            raise AccessError(self.env._("This transfer is not available."))
        return self._transfer_info(transfer, details=True)

    # ------------------------------------------------------------------
    # Write API
    # ------------------------------------------------------------------
    @api.model
    def create_transfer(self, warehouse_id, dest_warehouse_id, lines, note="", request_key=None):
        """New transfer from ``warehouse_id``. Another STIR waits for the accountant."""
        source = self._warehouse(warehouse_id)
        self._check_stock_user()
        Request = self.env["billo.request"]
        previous = Request._billo_lookup(request_key, "inventory.transfer")
        if previous is not None:
            return dict(self._transfer_info(previous.sudo()[:1]), duplicate_request=True) if previous else {}
        try:
            dest = self.env["stock.warehouse"].sudo().browse(int(dest_warehouse_id)).exists()
        except (TypeError, ValueError):
            dest = False
        if not dest or dest == source:
            raise ValidationError(self.env._("Choose another warehouse as the destination."))
        parsed = self._parse_lines(lines)
        kind = "internal" if dest.company_id == source.company_id else "intercompany"
        reservation = Request._billo_begin(request_key, "inventory.transfer", "billo.transfer")
        with billo_unique_guard(self.env):
            transfer = self.env["billo.transfer"].sudo().create({
                "name": self.env["ir.sequence"].sudo().next_by_code("billo.transfer") or "/",
                "kind": kind,
                "state": "to_approve" if kind == "intercompany" else "approved",
                "source_warehouse_id": source.id,
                "dest_warehouse_id": dest.id,
                "transit_location_id": self._transit_location(source, dest).id,
                "note": (note or "").strip()[:2000] or False,
                "line_ids": [Command.create({"product_id": p.id, "qty": q}) for p, q in parsed],
            })
        reservation._billo_done(transfer)
        return dict(self._transfer_info(transfer), duplicate_request=False)

    @api.model
    def approve_transfer(self, transfer_id):
        self.env["billo.workspace"]._billo_check_user()
        transfer = self._transfer(transfer_id)
        if not self._is_accountant() or transfer.source_company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("Only the accountant approves transfers between legal entities."))
        self.env.cr.execute("SELECT id FROM billo_transfer WHERE id = %s FOR UPDATE", [transfer.id])
        transfer.invalidate_recordset(["state"])
        if transfer.state != "to_approve":
            return self._transfer_info(transfer, details=True)
        transfer.write({"state": "approved", "approved_by": self.env.uid, "approved_at": fields.Datetime.now()})
        return self._transfer_info(transfer, details=True)

    @api.model
    def cancel_transfer(self, transfer_id):
        self.env["billo.workspace"]._billo_check_user()
        transfer = self._transfer(transfer_id)
        info = self._transfer_info(transfer, details=True) if self._can_see_transfer(transfer) else {}
        if not info.get("can_cancel"):
            raise AccessError(self.env._("This transfer cannot be cancelled anymore."))
        transfer.state = "cancel"
        return self._transfer_info(transfer, details=True)

    @api.model
    def ship_transfer(self, transfer_id):
        """Source warehouse sends the goods: stock → transit (FEFO lots)."""
        self.env["billo.workspace"]._billo_check_user()
        transfer = self._transfer(transfer_id)
        source = self._warehouse(transfer.source_warehouse_id.id)
        self._check_stock_user()
        self.env.cr.execute("SELECT id FROM billo_transfer WHERE id = %s FOR UPDATE", [transfer.id])
        transfer.invalidate_recordset(["state"])
        if transfer.state == "shipped":
            return self._transfer_info(transfer, details=True)  # repeated click
        if transfer.state != "approved":
            raise UserError(self.env._("The transfer %s is not ready to ship.", transfer.name))
        company = source.company_id
        transit = transfer.transit_location_id
        picking_type = source.int_type_id if transfer.kind == "internal" else source.out_type_id
        out = self.env["stock.picking"].with_company(company).create({
            "picking_type_id": picking_type.id,
            "location_id": source.lot_stock_id.id,
            "location_dest_id": transit.id,
            "origin": transfer.name,
            "user_id": self.env.uid,
            "company_id": company.id,
            "move_ids": [Command.create({
                "product_id": line.product_id.id,
                "product_uom_qty": line.qty,
                "product_uom": line.product_id.uom_id.id,
                "location_id": source.lot_stock_id.id,
                "location_dest_id": transit.id,
                "company_id": company.id,
            }) for line in transfer.line_ids],
        })
        out.action_confirm()
        out.action_assign()
        for move in out.move_ids:
            if float_compare(move.quantity, move.product_uom_qty, precision_rounding=move.product_uom.rounding) < 0:
                raise UserError(self.env._(
                    "Not enough %(product)s in %(warehouse)s: %(available)s of %(qty)s available.",
                    product=move.product_id.display_name, warehouse=source.name,
                    available=float_round(move.quantity, precision_rounding=move.product_uom.rounding),
                    qty=move.product_uom_qty))
            move.picked = True
        now = fields.Datetime.now()
        expired = out.move_line_ids.filtered(lambda ml: ml.lot_id.expiration_date and ml.lot_id.expiration_date <= now)
        if expired:
            raise UserError(self.env._(
                "Expired lots are not transferred: %s. Write them off first.",
                ", ".join(f"{ml.product_id.display_name} ({ml.lot_id.name})" for ml in expired)))
        if out.button_validate() is not True:
            raise UserError(self.env._("The shipment needs extra confirmation."))
        for line in transfer.line_ids:
            line.qty_shipped = sum(out.move_ids.filtered(lambda m, p=line.product_id: m.product_id == p).mapped("quantity"))
        # the receipt of the destination, waiting in its warehouse
        dest = transfer.dest_warehouse_id
        dest_company = dest.company_id
        in_type = dest.int_type_id if transfer.kind == "internal" else dest.in_type_id
        incoming = self.env["stock.picking"].sudo().with_company(dest_company).create({
            "picking_type_id": in_type.id,
            "location_id": transit.id,
            "location_dest_id": dest.lot_stock_id.id,
            "origin": transfer.name,
            "company_id": dest_company.id,
            "move_ids": [Command.create({
                "product_id": line.product_id.id,
                "product_uom_qty": line.qty_shipped,
                "product_uom": line.product_id.uom_id.id,
                "location_id": transit.id,
                "location_dest_id": dest.lot_stock_id.id,
                "company_id": dest_company.id,
            }) for line in transfer.line_ids if line.qty_shipped],
        })
        incoming.action_confirm()
        transfer.write({
            "state": "shipped", "out_picking_id": out.id, "in_picking_ids": [Command.link(incoming.id)],
            "shipped_by": self.env.uid, "shipped_at": fields.Datetime.now(),
        })
        return self._transfer_info(transfer, details=True)

    @api.model
    def receive_transfer(self, transfer_id, lines, close=False, request_key=None):
        """Destination receives ``[{line_id, qty}]``.

        The rest stays in transit (a new receipt waits for it); with
        ``close`` the rest is recorded as a shortage and the transfer ends.
        """
        self.env["billo.workspace"]._billo_check_user()
        transfer = self._transfer(transfer_id)
        dest = self._warehouse(transfer.dest_warehouse_id.id)
        self._check_stock_user()
        Request = self.env["billo.request"]
        previous = Request._billo_lookup(request_key, "inventory.transfer.receive")
        if previous is not None:
            return dict(self._transfer_info(transfer, details=True), duplicate_request=True)
        self.env.cr.execute("SELECT id FROM billo_transfer WHERE id = %s FOR UPDATE", [transfer.id])
        transfer.invalidate_recordset(["state"])
        if transfer.state != "shipped":
            raise UserError(self.env._("The transfer %s is not in transit.", transfer.name))
        if not isinstance(lines, list):
            raise ValidationError(self.env._("Invalid document line."))
        wanted = {}
        for item in lines:
            try:
                line = transfer.line_ids.filtered(lambda l, i=int(item.get("line_id")): l.id == i)
                qty = float(item.get("qty") or 0)
            except (TypeError, ValueError, AttributeError):
                raise ValidationError(self.env._("Invalid product or quantity.")) from None
            if not line:
                raise ValidationError(self.env._("Invalid document line."))
            rounding = line.product_id.uom_id.rounding
            in_transit = line.qty_shipped - line.qty_received - line.qty_shortage
            if float_compare(qty, 0.0, precision_rounding=rounding) < 0 \
                    or float_compare(qty, in_transit, precision_rounding=rounding) > 0:
                raise ValidationError(self.env._(
                    "%(product)s: you can receive from 0 to %(qty)s.",
                    product=line.product_id.display_name, qty=float_round(in_transit, precision_rounding=rounding)))
            wanted[line] = qty
        if not any(not float_is_zero(q, precision_rounding=l.product_id.uom_id.rounding) for l, q in wanted.items()) \
                and not close:
            raise ValidationError(self.env._("Enter the received quantity."))
        reservation = Request._billo_begin(request_key, "inventory.transfer.receive", "billo.transfer")
        incoming = transfer.in_picking_ids.filtered(lambda p: p.state not in ("done", "cancel"))[:1]
        if incoming:
            incoming = incoming.sudo().with_company(dest.company_id)
            incoming.action_assign()
            for move in incoming.move_ids:
                line = transfer.line_ids.filtered(lambda l, p=move.product_id: l.product_id == p)[:1]
                qty = wanted.get(line, 0.0)
                # take the reserved lots in order until the received quantity is reached
                left = qty
                for ml in move.move_line_ids.sorted(lambda m: (m.lot_id.expiration_date or fields.Datetime.now(), m.id)):
                    take = min(ml.quantity, left)
                    ml.quantity = take
                    left -= take
                if float_compare(left, 0.0, precision_rounding=move.product_uom.rounding) > 0:
                    raise UserError(self.env._(
                        "%(product)s is not in transit anymore. Reload the transfer.", product=move.product_id.display_name))
                move.picked = True
            moves_with_qty = incoming.move_ids.filtered(lambda m: not float_is_zero(m.quantity, precision_rounding=m.product_uom.rounding))
            if moves_with_qty:
                context = {"skip_backorder": True, "skip_sms": True}
                if close:
                    context["picking_ids_not_to_backorder"] = incoming.ids
                if incoming.with_context(**context).button_validate() is not True:
                    raise UserError(self.env._("The receipt needs extra confirmation."))
                backorder = self.env["stock.picking"].sudo().search([("backorder_id", "=", incoming.id)])
                if backorder:
                    transfer.in_picking_ids = [Command.link(b.id) for b in backorder]
            elif close:
                incoming.action_cancel()
        for line, qty in wanted.items():
            line.qty_received += qty
        if close:
            for line in transfer.line_ids:
                rest = line.qty_shipped - line.qty_received - line.qty_shortage
                if float_compare(rest, 0.0, precision_rounding=line.product_id.uom_id.rounding) > 0:
                    line.qty_shortage += rest
                    transfer.has_shortage = True
        vals = {"received_by": self.env.uid, "received_at": fields.Datetime.now()}
        if close or all(float_compare(l.qty_received + l.qty_shortage, l.qty_shipped,
                                      precision_rounding=l.product_id.uom_id.rounding) >= 0 for l in transfer.line_ids):
            vals["state"] = "done"
        transfer.write(vals)
        reservation._billo_done(transfer)
        return dict(self._transfer_info(transfer, details=True), duplicate_request=False)
