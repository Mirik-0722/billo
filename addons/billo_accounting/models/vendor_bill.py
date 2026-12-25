from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import float_round

MAX_PENDING = 50


class StockPicking(models.Model):
    _inherit = "stock.picking"

    billo_bill_id = fields.Many2one(
        "account.move", "Billo: supplier invoice", readonly=True, copy=False, index="btree_not_null",
        help="The supplier invoice entered in Billo for this receipt.")
    billo_bill_skip = fields.Boolean(
        "Billo: no supplier invoice", readonly=True, copy=False,
        help="The accountant marked that this receipt gets no supplier invoice (opening stock, own goods).")


class BilloVendorBill(models.AbstractModel):
    """Supplier invoice of a receipt.

    A receipt of the warehouse moves goods only. The accountant or the head
    turns it into a supplier invoice: supplier, the number and date of the
    supplier's document, prices and VAT. The invoice is a vendor bill of
    Odoo, and Odoo posts it: goods (or purchases), input VAT, debt to the
    supplier. Billo creates no entry of its own.
    """

    _inherit = "billo.accounting"

    # ---------------------------------------------------------------- scope
    @api.model
    def _bill_companies(self, company_id):
        self._check_user()
        allowed = self.env.user.company_ids
        if company_id:
            companies = allowed.filtered(lambda c: c.id == int(company_id))
            if not companies:
                raise AccessError(self.env._("This branch is not available."))
            return companies
        return allowed

    @api.model
    def _bill_receipt_domain(self, companies):
        """Finished receipts from suppliers (not transfers between branches)."""
        return [("company_id", "in", companies.ids), ("state", "=", "done"), ("picking_type_code", "=", "incoming"),
                ("location_id.usage", "=", "supplier")]

    @api.model
    def _bill_pending(self, companies, extra=None, limit=None):
        domain = self._bill_receipt_domain(companies) + [("billo_bill_id", "=", False), ("billo_bill_skip", "=", False)]
        return self.env["stock.picking"].sudo().search(domain + (extra or []), order="date_done desc, id desc", limit=limit)

    @api.model
    def _bill_receipt(self, company_id, picking_id):
        companies = self._bill_companies(company_id)
        picking = self._bill_pending(companies, [("id", "=", int(picking_id or 0))])
        if not picking:
            raise ValidationError(self.env._("This receipt already has a supplier invoice or is not available."))
        return picking

    @api.model
    def _bill_taxes(self, root):
        return self.env["account.tax"].sudo().search(
            [("type_tax_use", "=", "purchase"), ("company_id", "=", root.id), ("amount_type", "=", "percent")],
            order="sequence, id")

    @api.model
    def _bill_suppliers(self):
        return self.env["res.partner"].sudo().search(
            [("supplier_rank", ">", 0), ("active", "=", True)], order="name", limit=500)

    # ---------------------------------------------------------------- page sections
    @api.model
    def _bill_receipt_row(self, picking):
        moves = picking.move_ids.filtered(lambda m: m.quantity > 0)
        return {
            "id": picking.id, "name": picking.name, "date": fields.Date.to_string(
                fields.Datetime.context_timestamp(self, picking.date_done).date()) if picking.date_done else "",
            "branch": picking.company_id.name, "warehouse": picking.picking_type_id.warehouse_id.name or "",
            "partner": picking.partner_id.name or "", "lines": len(moves),
        }

    @api.model
    def _invoices(self, companies, date_from, date_to, limit=50):
        result = super()._invoices(companies, date_from, date_to, limit=limit)
        bills = self.env["stock.picking"].sudo().search(
            [("billo_bill_id", "in", [row["id"] for row in result["rows"]])])
        receipts = {p.billo_bill_id.id: p.name for p in bills}
        for row in result["rows"]:
            row["receipt"] = receipts.get(row["id"], "")
        pending = self._bill_pending(companies, limit=MAX_PENDING)
        result["pending"] = [self._bill_receipt_row(p) for p in pending]
        result["pending_count"] = self.env["stock.picking"].sudo().search_count(
            self._bill_receipt_domain(companies) + [("billo_bill_id", "=", False), ("billo_bill_skip", "=", False)])
        day_from = fields.Datetime.to_string(fields.Datetime.to_datetime(date_from))
        day_to = fields.Date.to_string(date_to) + " 23:59:59"
        result["pending_period"] = len(self._bill_pending(
            companies, [("date_done", ">=", day_from), ("date_done", "<=", day_to)]))
        return result

    @api.model
    def _purchases_expensed(self, companies, date_from, date_to):
        """Stock goods that supplier invoices posted straight to the cost account.

        Odoo does this while the cost posting is off: the purchase is an
        expense until the period-end stock entry. The page already counts the
        cost of what was sold from the sale lines, so these purchases must
        not be counted as cost once more.
        """
        total = self.env["account.move.line"].sudo()._read_group([
            ("company_id", "in", companies.ids), ("parent_state", "=", "posted"),
            ("date", ">=", date_from), ("date", "<=", date_to), ("display_type", "=", "product"),
            ("move_id.move_type", "in", ("in_invoice", "in_refund")), ("product_id.is_storable", "=", True),
            ("account_id.account_type", "=", "expense_direct_cost")], [], ["balance:sum"])[0][0]
        return round(total or 0.0, 2)

    @api.model
    def _pl(self, companies, date_from, date_to):
        pl = super()._pl(companies, date_from, date_to)
        purchases = self._purchases_expensed(companies, date_from, date_to)
        pl["purchases_expensed"] = purchases
        if purchases:
            for key, sign in (("cogs", -1), ("cogs_posted", -1), ("gross", 1), ("profit", 1)):
                pl[key] = round(pl[key] + sign * purchases, 2)
        return pl

    @api.model
    def _checks(self, companies, date_from, date_to, cash_bank, invoices, taxes):
        checks = super()._checks(companies, date_from, date_to, cash_bank, invoices, taxes)
        _ = self.env._
        for check in checks:
            if check["key"] == "invoices":
                check["ok"] = check["ok"] and not invoices.get("pending_period")
                check["note"] = _("%(note)s; receipts without a supplier invoice: %(n)s",
                                  note=check["note"], n=invoices.get("pending_period", 0))
        return checks

    # ---------------------------------------------------------------- page API
    @api.model
    def get_vendor_bill_form(self, company_id, picking_id):
        picking = self._bill_receipt(company_id, picking_id)
        company = picking.company_id
        root = company.root_id
        taxes = self._bill_taxes(root)
        default_tax = root.account_purchase_tax_id if root.account_purchase_tax_id in taxes else taxes[:1]
        row = self._bill_receipt_row(picking)
        return {
            **row, "partner_id": picking.partner_id.id if picking.partner_id.supplier_rank else False,
            "today": fields.Date.to_string(fields.Date.context_today(self)),
            "currency_id": company.currency_id.id,
            "lines": [{
                "move_id": move.id, "product": move.product_id.display_name, "qty": move.quantity,
                "uom": move.product_uom.name or "", "price": move.product_id.with_company(company).standard_price,
            } for move in picking.move_ids if move.quantity > 0],
            "suppliers": [{"id": p.id, "name": p.name, "tin": p.vat or ""} for p in self._bill_suppliers()],
            "taxes": [{"id": t.id, "name": t.name, "amount": t.amount, "included": bool(t.price_include)} for t in taxes],
            "tax_id": default_tax.id or False,
        }

    @api.model
    def _bill_partner(self, vals):
        _ = self.env._
        Partner = self.env["res.partner"].sudo()
        if vals.get("partner_id"):
            partner = self._bill_suppliers().filtered(lambda p: p.id == int(vals["partner_id"]))
            if not partner:
                raise ValidationError(_("Choose the supplier."))
            return partner
        name = (vals.get("partner_name") or "").strip()
        tin = "".join((vals.get("partner_tin") or "").split())
        if len(name) < 2:
            raise ValidationError(_("Enter the name of the supplier."))
        if tin and (not tin.isdigit() or len(tin) not in (9, 14)):
            raise ValidationError(_("STIR has 9 digits (JShShIR has 14)."))
        if tin:
            same = Partner.search([("vat", "=", tin), ("supplier_rank", ">", 0)], limit=1)
            if same:
                return same
        return Partner.create({"name": name[:120], "vat": tin or False, "is_company": True, "supplier_rank": 1,
                               "company_id": False})

    @api.model
    def create_vendor_bill(self, company_id, picking_id, vals):
        """Enter the supplier invoice of a receipt; Odoo posts it."""
        picking = self._bill_receipt(company_id, picking_id)
        # Two accountants must not invoice the same receipt at once.
        self.env.cr.execute("SELECT id FROM stock_picking WHERE id = %s FOR UPDATE NOWAIT", [picking.id])
        vals = vals or {}
        _ = self.env._
        company = picking.company_id
        root = company.root_id
        try:
            day = fields.Date.to_date(vals.get("date"))
            prices = {int(line["move_id"]): float(line["price"]) for line in vals.get("lines") or []}
            tax_id = int(vals.get("tax_id") or 0)
        except (TypeError, ValueError, KeyError):
            raise ValidationError(_("Check the date and the prices.")) from None
        if not day or day > fields.Date.context_today(self):
            raise ValidationError(_("The date of the invoice cannot be in the future."))
        moves = picking.move_ids.filtered(lambda m: m.quantity > 0)
        if set(prices) != set(moves.ids):
            raise ValidationError(_("The receipt has changed: open it again."))
        if any(price < 0 for price in prices.values()) or not any(prices.values()):
            raise ValidationError(_("Enter the purchase prices."))
        tax = self._bill_taxes(root).filtered(lambda t: t.id == tax_id)
        if tax_id and not tax:
            raise ValidationError(_("Choose the VAT of the invoice."))
        journal = self.env["account.journal"].sudo().search(
            [("type", "=", "purchase"), ("company_id", "in", (company | root).ids)], order="company_id desc, id", limit=1)
        if not journal:
            raise ValidationError(_("The legal entity has no purchase journal."))
        partner = self._bill_partner(vals)
        ref = (vals.get("ref") or "").strip()[:60]
        digits = self.env["decimal.precision"].precision_get("Product Price")
        bill = self.env["account.move"].sudo().with_company(company).create({
            "move_type": "in_invoice", "journal_id": journal.id, "partner_id": partner.id,
            "invoice_date": day, "date": day, "ref": ref or picking.name, "invoice_origin": picking.name,
            "invoice_line_ids": [(0, 0, {
                "product_id": move.product_id.id, "quantity": move.quantity,
                "product_uom_id": move.product_uom.id, "price_unit": float_round(prices[move.id], precision_digits=digits),
                "tax_ids": [(6, 0, tax.ids)],
            }) for move in moves],
        })
        bill.action_post()
        values = {"billo_bill_id": bill.id}
        if not picking.partner_id:
            values["partner_id"] = partner.id
        picking.write(values)
        return {"id": bill.id, "name": bill.name, "untaxed": bill.amount_untaxed, "tax": bill.amount_tax,
                "total": bill.amount_total}

    @api.model
    def skip_vendor_bill(self, company_id, picking_id):
        """Mark a receipt that gets no supplier invoice (opening stock, own goods)."""
        self._bill_receipt(company_id, picking_id).write({"billo_bill_skip": True})
        return True

    @api.model
    def cancel_vendor_bill(self, company_id, bill_id):
        """Take a wrongly entered supplier invoice back: the receipt waits for an invoice again."""
        companies = self._bill_companies(company_id)
        picking = self.env["stock.picking"].sudo().search(
            [("billo_bill_id", "=", int(bill_id or 0)), ("company_id", "in", companies.ids)], limit=1)
        if not picking:
            raise ValidationError(self.env._("This invoice was not entered from a receipt in Billo."))
        bill = picking.billo_bill_id
        if bill.state == "posted":
            bill.button_draft()
        if bill.state != "cancel":
            bill.button_cancel()
        picking.billo_bill_id = False
        return True
