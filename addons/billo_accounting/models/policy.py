from odoo import api, models
from odoo.exceptions import AccessError, ValidationError

# The accounts proposed first (the national chart of Uzbekistan, l10n_uz).
SUGGESTED_STOCK = "2920"  # goods in retail
SUGGESTED_COGS = "9120"  # cost of goods for resale


class BilloAccountingPolicy(models.AbstractModel):
    """Accounting policy of a legal entity: how the cost of the goods sold is posted.

    Billo does not create the entries. With the cost posting switched on,
    Odoo adds “Dr cost of goods sold / Cr stock” to the entry of every closed
    cash desk day (stock valuation “at invoicing”). Until then the page shows
    the cost as an estimate taken from the sale lines.
    """

    _inherit = "billo.accounting"

    # ---------------------------------------------------------------- scope
    @api.model
    def _policy_scope(self, company_id):
        """Head company (the legal entity) of the branch, and all its branches."""
        self._check_user()
        allowed = self.env.user.company_ids
        company = allowed.filtered(lambda c: c.id == int(company_id or 0))[:1] or self.env.company
        if company not in allowed:
            raise AccessError(self.env._("This branch is not available."))
        root = company.sudo().root_id
        return root, self.env["res.company"].sudo().search([("id", "child_of", root.id)])

    @api.model
    def _policy_accounts(self, root, account_type):
        accounts = self.env["account.account"].sudo().with_company(root).search(
            [("account_type", "=", account_type), ("company_ids", "in", root.ids)], order="code")
        return accounts

    @api.model
    def _cost_posted(self, root):
        return root.inventory_valuation == "real_time" and bool(root.account_stock_valuation_id)

    # ---------------------------------------------------------------- estimate
    @api.model
    def _cogs_estimate(self, companies, date_from, date_to):
        """Cost of the sales of the period that no entry carries, from the sale lines.

        A sale is posted by the entry of its closed day, or by its invoice. The
        cost is in that entry only for goods kept in stock, and only when the
        cost posting was on. Everything else is the estimate.
        """
        period = [("date", ">=", date_from), ("date", "<=", date_to), ("state", "=", "posted")]
        Move = self.env["account.move"].sudo()
        session_moves = self.env["pos.session"].sudo().search([
            ("company_id", "in", companies.ids), ("state", "=", "closed"), ("move_id.state", "=", "posted"),
            ("move_id.date", ">=", date_from), ("move_id.date", "<=", date_to)]).move_id
        invoices = Move.search(period + [("company_id", "in", companies.ids), ("pos_order_ids", "!=", False)])
        moves = session_moves | invoices
        if not moves:
            return 0.0
        with_cost = [move.id for move, in self.env["account.move.line"].sudo()._read_group(
            [("move_id", "in", moves.ids), ("account_id.account_type", "=", "expense_direct_cost")], ["move_id"])]
        domain = [
            ("order_id.state", "in", ("paid", "done", "invoiced")),
            "|", ("order_id.account_move", "in", invoices.ids),
            "&", ("order_id.account_move", "=", False), ("order_id.session_id.move_id", "in", session_moves.ids),
            "|", ("product_id.is_storable", "=", False),
            "|", "&", ("order_id.account_move", "!=", False), ("order_id.account_move", "not in", with_cost),
            "&", ("order_id.account_move", "=", False), ("order_id.session_id.move_id", "not in", with_cost),
        ]
        total = self.env["pos.order.line"].sudo()._read_group(domain, [], ["total_cost:sum"])[0][0]
        return round(total or 0.0, 2)

    @api.model
    def _pl(self, companies, date_from, date_to):
        pl = super()._pl(companies, date_from, date_to)
        estimate = self._cogs_estimate(companies, date_from, date_to)
        pl["cogs_posted"] = pl["cogs"]
        pl["cogs_estimate"] = estimate
        if estimate:
            pl["cogs"] = round(pl["cogs"] + estimate, 2)
            pl["gross"] = round(pl["gross"] - estimate, 2)
            pl["profit"] = round(pl["profit"] - estimate, 2)
        return pl

    @api.model
    def _checks(self, companies, date_from, date_to, cash_bank, invoices, taxes):
        checks = super()._checks(companies, date_from, date_to, cash_bank, invoices, taxes)
        _ = self.env._
        posted = all(self._cost_posted(root) for root in companies.sudo().root_id)
        note = _("posted with every closed day") if posted else \
            _("the cost is not posted: switch it on in the accounting policy")
        checks.insert(1, {"key": "cogs", "label": _("Cost of goods sold"), "ok": posted, "note": note})
        return checks

    # ---------------------------------------------------------------- page API
    @api.model
    def get_data(self, company_id, period):
        data = super().get_data(company_id, period)
        companies, _date_from, _date_to = self._scope(company_id, period)
        data["cost_posted"] = all(self._cost_posted(root) for root in companies.sudo().root_id)
        return data

    @api.model
    def get_policy(self, company_id):
        root, branches = self._policy_scope(company_id)
        stock_accounts = self._policy_accounts(root, "asset_current")
        cogs_accounts = self._policy_accounts(root, "expense_direct_cost")
        stock = root.account_stock_valuation_id or stock_accounts.filtered(lambda a: a.code == SUGGESTED_STOCK)[:1]
        cogs = root.expense_account_id if root.expense_account_id in cogs_accounts else \
            cogs_accounts.filtered(lambda a: a.code == SUGGESTED_COGS)[:1]
        Product = self.env["product.product"].sudo().with_company(root)
        storable = Product.search([("is_storable", "=", True)])
        stock_value = 0.0
        for product, quantity in self.env["stock.quant"].sudo()._read_group(
                [("company_id", "in", branches.ids), ("location_id.usage", "=", "internal")],
                ["product_id"], ["quantity:sum"]):
            stock_value += quantity * product.with_company(root).standard_price
        stock_balance = sum(self.env["account.move.line"].sudo()._read_group(
            [("company_id", "in", branches.ids), ("parent_state", "=", "posted"), ("account_id", "=", stock.id)],
            [], ["balance:sum"])[0]) if stock else 0.0
        methods = dict(root._fields["cost_method"]._description_selection(self.env))
        return {
            "company_id": root.id, "company": root.name, "tin": root.vat or "",
            "branches": [b.name for b in branches if b != root],
            "can_edit": root in self.env.user.company_ids,
            "method": "real_time" if self._cost_posted(root) else "off",
            "stock_account_id": stock.id or False, "cogs_account_id": cogs.id or False,
            "stock_accounts": [{"id": a.id, "name": f"{a.code} {a.name}"} for a in stock_accounts],
            "cogs_accounts": [{"id": a.id, "name": f"{a.code} {a.name}"} for a in cogs_accounts],
            "cost_method": methods.get(root.cost_method, root.cost_method),
            "products": len(storable),
            "products_without_cost": len(storable.filtered(lambda p: not p.standard_price)),
            "stock_value": round(stock_value, 2), "stock_balance": round(stock_balance or 0.0, 2),
            "currency_id": root.currency_id.id,
        }

    @api.model
    def save_policy(self, company_id, vals):
        """Switch the posting of the cost on or off for the legal entity and its branches."""
        root, branches = self._policy_scope(company_id)
        if root not in self.env.user.company_ids:
            raise AccessError(self.env._("The accounting policy is changed from the head company of the legal entity."))
        vals = vals or {}
        method = vals.get("method")
        if method not in ("off", "real_time"):
            raise ValidationError(self.env._("Choose how the cost is posted."))
        if method == "off":
            branches.write({"inventory_valuation": "periodic"})
            branches._set_category_defaults()
            return self.get_policy(root.id)
        stock = self._policy_accounts(root, "asset_current").filtered(lambda a: a.id == int(vals.get("stock_account_id") or 0))
        cogs = self._policy_accounts(root, "expense_direct_cost").filtered(lambda a: a.id == int(vals.get("cogs_account_id") or 0))
        if not stock:
            raise ValidationError(self.env._("Choose the stock account."))
        if not cogs:
            raise ValidationError(self.env._("Choose the account of the cost of goods sold."))
        journal = root.account_stock_journal_id or self.env["account.journal"].sudo().search(
            [("company_id", "=", root.id), ("type", "=", "general"), ("code", "=", "STJ")], limit=1)
        values = {
            "inventory_valuation": "real_time", "account_stock_valuation_id": stock.id, "expense_account_id": cogs.id,
        }
        if journal:
            values["account_stock_journal_id"] = journal.id
        branches.write(values)
        # Odoo reads the method and the accounts from the defaults of the product categories.
        branches._set_category_defaults()
        return self.get_policy(root.id)
