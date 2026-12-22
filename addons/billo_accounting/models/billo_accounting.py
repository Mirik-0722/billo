import calendar
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

INVOICE_TYPES = ("out_invoice", "out_refund", "in_invoice", "in_refund")
PL_TYPES = ("income", "income_other", "expense", "expense_direct_cost", "expense_depreciation")


class BilloAccounting(models.AbstractModel):
    """Server side of the “Accounting” page (read only over posted entries)."""

    _name = "billo.accounting"
    _description = "Billo accounting page"

    # ---------------------------------------------------------------- scope
    @api.model
    def _check_user(self):
        self.env["billo.workspace"]._billo_check_user()
        user = self.env.user
        if not (user.has_group("billo_core.group_billo_accountant") or user.has_group("billo_core.group_billo_network_head")):
            raise AccessError(self.env._("Only the accountant and the head of the network see the accounting."))

    @api.model
    def _scope(self, company_id, period):
        """Companies and dates of the request (company False = all branches of the user)."""
        self._check_user()
        allowed = self.env.user.company_ids
        if company_id:
            companies = allowed.filtered(lambda c: c.id == int(company_id))
            if not companies:
                raise AccessError(self.env._("This branch is not available."))
        else:
            companies = allowed
        try:
            year, month = (int(x) for x in str(period or "").split("-"))
            date_from = date(year, month, 1)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid period.")) from None
        date_to = date(year, month, calendar.monthrange(year, month)[1])
        return companies, date_from, date_to

    @api.model
    def _lines(self, companies, domain):
        return self.env["account.move.line"].sudo().search(
            [("company_id", "in", companies.ids), ("parent_state", "=", "posted")] + domain)

    @api.model
    def _sum_by_type(self, companies, date_from, date_to):
        """Balance (debit − credit) per account type over the period (date_from False = since the start)."""
        domain = [("company_id", "in", companies.ids), ("parent_state", "=", "posted"), ("date", "<=", date_to)]
        if date_from:
            domain.append(("date", ">=", date_from))
        groups = self.env["account.move.line"].sudo()._read_group(domain, ["account_id"], ["balance:sum"])
        result = {}
        for account, balance in groups:
            result[account.account_type] = result.get(account.account_type, 0.0) + balance
        return result

    # ---------------------------------------------------------------- sections
    @api.model
    def _pl(self, companies, date_from, date_to):
        by = self._sum_by_type(companies, date_from, date_to)
        revenue = -(by.get("income", 0.0))
        other_income = -(by.get("income_other", 0.0))
        cogs = by.get("expense_direct_cost", 0.0)
        opex = by.get("expense", 0.0) + by.get("expense_depreciation", 0.0)
        gross = revenue - cogs
        return {
            "revenue": round(revenue, 2), "other_income": round(other_income, 2), "cogs": round(cogs, 2),
            "gross": round(gross, 2), "opex": round(opex, 2), "profit": round(gross + other_income - opex, 2),
        }

    @api.model
    def _balance(self, companies, date_to):
        by = self._sum_by_type(companies, False, date_to)
        get = by.get
        cash = get("asset_cash", 0.0)
        receivable = get("asset_receivable", 0.0)
        inventory_like = get("asset_current", 0.0) + get("asset_prepayments", 0.0)
        non_current = get("asset_non_current", 0.0) + get("asset_fixed", 0.0)
        assets = cash + receivable + inventory_like + non_current
        liabilities = -sum(v for k, v in by.items() if k.startswith("liability"))
        earnings = -sum(by.get(k, 0.0) for k in PL_TYPES)
        equity = -(get("equity", 0.0) + get("equity_unaffected", 0.0)) + earnings
        return {
            "cash": round(cash, 2), "receivable": round(receivable, 2), "current": round(inventory_like, 2),
            "non_current": round(non_current, 2), "assets": round(assets, 2), "liabilities": round(liabilities, 2),
            "equity": round(equity, 2), "liabilities_equity": round(liabilities + equity, 2),
            "earnings": round(earnings, 2),
        }

    @api.model
    def _move_row(self, move):
        lines = move.line_ids
        debit = max(lines, key=lambda l: l.debit, default=lines)
        credit = max(lines, key=lambda l: l.credit, default=lines)
        return {
            "id": move.id, "date": fields.Date.to_string(move.date), "name": move.name or "",
            "ref": move.ref or move.journal_id.name or "", "journal": move.journal_id.name,
            "debit_account": debit.account_id.display_name if debit else "",
            "credit_account": credit.account_id.display_name if credit else "",
            "amount": round(sum(lines.mapped("debit")), 2), "company": move.company_id.name,
        }

    @api.model
    def _entries(self, companies, date_from, date_to, limit=50):
        Move = self.env["account.move"].sudo()
        domain = [("company_id", "in", companies.ids), ("state", "=", "posted"),
                  ("date", ">=", date_from), ("date", "<=", date_to)]
        moves = Move.search(domain, order="date desc, id desc", limit=limit)
        lines = self._lines(companies, [("date", ">=", date_from), ("date", "<=", date_to)])
        debit = round(sum(lines.mapped("debit")), 2)
        credit = round(sum(lines.mapped("credit")), 2)
        return {
            "rows": [self._move_row(m) for m in moves], "count": Move.search_count(domain),
            "debit": debit, "credit": credit, "difference": round(debit - credit, 2),
        }

    @api.model
    def _invoices(self, companies, date_from, date_to, limit=50):
        Move = self.env["account.move"].sudo()
        domain = [("company_id", "in", companies.ids), ("move_type", "in", INVOICE_TYPES),
                  ("date", ">=", date_from), ("date", "<=", date_to)]
        invoices = Move.search(domain, order="date desc, id desc", limit=limit)
        _ = self.env._
        kinds = {"out_invoice": _("Sale"), "out_refund": _("Sale return"), "in_invoice": _("Purchase"),
                 "in_refund": _("Purchase return")}
        states = {"draft": _("Draft"), "posted": _("Posted"), "cancel": _("Cancelled")}
        return {
            "rows": [{
                "id": inv.id, "name": inv.name if inv.name and inv.name != "/" else _("Draft"),
                "date": fields.Date.to_string(inv.invoice_date or inv.date), "partner": inv.partner_id.name or "",
                "kind": kinds[inv.move_type], "amount": round(inv.amount_total, 2), "state": inv.state,
                "state_label": states.get(inv.state, inv.state), "ehf": _("Not sent (EHF is a separate process)"),
            } for inv in invoices],
            "count": Move.search_count(domain),
            "draft": Move.search_count(domain + [("state", "=", "draft")]),
        }

    @api.model
    def _cash_bank(self, companies, date_from, date_to, limit=50):
        journals = self.env["account.journal"].sudo().search(
            [("type", "in", ("cash", "bank")), ("company_id", "in", (companies | companies.root_id).ids)])
        accounts = journals.default_account_id
        result = {"cash": 0.0, "bank": 0.0, "in": 0.0, "out": 0.0, "rows": [], "unreconciled": 0}
        if not accounts:
            return result
        for journal in journals:
            lines = self._lines(companies, [("account_id", "=", journal.default_account_id.id), ("date", "<=", date_to)])
            result["cash" if journal.type == "cash" else "bank"] += sum(lines.mapped("balance"))
        period = self._lines(companies, [("account_id", "in", accounts.ids), ("date", ">=", date_from), ("date", "<=", date_to)])
        result["in"] = round(sum(period.mapped("debit")), 2)
        result["out"] = round(sum(period.mapped("credit")), 2)
        _ = self.env._
        by_account = {j.default_account_id.id: j for j in journals}
        for line in period.sorted(lambda l: (l.date, l.id), reverse=True)[:limit]:
            journal = by_account.get(line.account_id.id)
            result["rows"].append({
                "id": line.id, "date": fields.Date.to_string(line.date),
                "name": line.move_id.ref or line.name or line.move_id.name,
                "account": _("Cash") if journal and journal.type == "cash" else _("Bank"),
                "journal": journal.name if journal else line.account_id.display_name,
                "kind": _("Income") if line.balance > 0 else _("Expense"), "amount": round(abs(line.balance), 2),
            })
        result["cash"] = round(result["cash"], 2)
        result["bank"] = round(result["bank"], 2)
        result["unreconciled"] = self.env["account.bank.statement.line"].sudo().search_count([
            ("company_id", "in", companies.ids), ("is_reconciled", "=", False),
            ("date", ">=", date_from), ("date", "<=", date_to)])
        return result

    @api.model
    def _taxes(self, companies, date_from, date_to, pl):
        lines = self._lines(companies, [("tax_line_id", "!=", False), ("date", ">=", date_from), ("date", "<=", date_to)])
        sales = -sum(lines.filtered(lambda l: l.tax_line_id.type_tax_use == "sale").mapped("balance"))
        purchases = sum(lines.filtered(lambda l: l.tax_line_id.type_tax_use == "purchase").mapped("balance"))
        tins = [c.vat for c in companies if c.vat]
        _ = self.env._
        return {
            "tin": ", ".join(tins), "tin_missing": not tins or len(tins) < len(companies),
            "cards": [
                {"key": "vat", "title": _("VAT data"), "rows": [
                    {"label": _("VAT on sales"), "value": round(sales, 2)},
                    {"label": _("VAT on purchases"), "value": round(purchases, 2)},
                    {"label": _("VAT to pay"), "value": round(sales - purchases, 2)}]},
                {"key": "profit", "title": _("Profit tax data"), "rows": [
                    {"label": _("Profit before tax"), "value": pl["profit"]}],
                 "note": _("The rate and adjustments are confirmed by the accountant.")},
                {"key": "turnover", "title": _("Turnover tax data"), "rows": [
                    {"label": _("Revenue"), "value": pl["revenue"]}],
                 "note": _("Only for a company on the turnover tax.")},
                {"key": "payroll", "title": _("Payroll and social tax data"), "rows": [],
                 "note": _("Salaries are not kept in Billo yet.")},
            ],
        }

    @api.model
    def _checks(self, companies, date_from, date_to, cash_bank, invoices, taxes):
        _ = self.env._
        Session = self.env["pos.session"].sudo()
        open_sessions = Session.search_count([("company_id", "in", companies.ids), ("state", "!=", "closed"),
                                              ("start_at", "<=", fields.Date.to_string(date_to) + " 23:59:59")])
        orders = self.env["pos.order"].sudo().search([
            ("company_id", "in", companies.ids), ("state", "in", ("paid", "done", "invoiced")),
            ("date_order", ">=", fields.Date.to_string(date_from) + " 00:00:00"),
            ("date_order", "<=", fields.Date.to_string(date_to) + " 23:59:59")])
        not_posted = len(orders.filtered(lambda o: o.state == "paid"))
        Transfer = self.env["billo.transfer"].sudo()
        involved = ["|", ("source_company_id", "in", companies.ids), ("dest_company_id", "in", companies.ids)]
        to_approve = Transfer.search_count(involved + [("state", "=", "to_approve")])
        in_transit = Transfer.search_count(involved + [("state", "=", "shipped")])
        shortages = Transfer.search_count(involved + [("has_shortage", "=", True),
                                                      ("received_at", ">=", fields.Date.to_string(date_from) + " 00:00:00"),
                                                      ("received_at", "<=", fields.Date.to_string(date_to) + " 23:59:59")])
        return [
            {"key": "pos", "label": _("Sales operations"), "ok": not open_sessions and not not_posted,
             "note": _("open shifts: %(s)s, sales not posted yet: %(o)s", s=open_sessions, o=not_posted),
             "pos_total": round(sum(orders.mapped("amount_total")), 2)},
            {"key": "cash_bank", "label": _("Cash and bank"), "ok": not cash_bank["unreconciled"],
             "note": _("unreconciled bank lines: %s", cash_bank["unreconciled"])},
            {"key": "invoices", "label": _("Invoices"), "ok": not invoices["draft"],
             "note": _("draft invoices: %s", invoices["draft"])},
            {"key": "transfers", "label": _("Transfers between branches"),
             "ok": not to_approve and not in_transit and not shortages,
             "note": _("waiting for approval: %(a)s, in transit: %(t)s, shortages: %(s)s",
                       a=to_approve, t=in_transit, s=shortages)},
            {"key": "taxes", "label": _("Tax reports"), "ok": False,
             "note": _("STIR is missing") if taxes["tin_missing"] else _("drafts: check with the accountant")},
        ]

    # ---------------------------------------------------------------- page API
    @api.model
    def get_filters(self):
        self._check_user()
        today = fields.Date.context_today(self)
        months = []
        year, month = today.year, today.month
        for _i in range(12):
            months.append(f"{year:04d}-{month:02d}")
            month -= 1
            if not month:
                year, month = year - 1, 12
        return {
            "companies": [{"id": c.id, "name": c.name, "vat": c.vat or ""} for c in self.env.user.company_ids],
            "all_allowed": self.env.user.has_group("billo_core.group_billo_network_head"),
            "is_accountant": self.env.user.has_group("billo_core.group_billo_accountant"),
            "periods": months,
            "default_company": self.env.company.id,
        }

    @api.model
    def get_data(self, company_id, period):
        if not company_id and not self.env.user.has_group("billo_core.group_billo_network_head"):
            raise AccessError(self.env._("Choose a branch."))
        companies, date_from, date_to = self._scope(company_id, period)
        pl = self._pl(companies, date_from, date_to)
        entries = self._entries(companies, date_from, date_to)
        invoices = self._invoices(companies, date_from, date_to)
        cash_bank = self._cash_bank(companies, date_from, date_to)
        taxes = self._taxes(companies, date_from, date_to, pl)
        return {
            "company": companies.name if len(companies) == 1 else self.env._("All branches"),
            "tin": companies.vat if len(companies) == 1 else "", "currency_id": companies[:1].currency_id.id,
            "date_from": fields.Date.to_string(date_from), "date_to": fields.Date.to_string(date_to),
            "pl": pl, "balance": self._balance(companies, date_to), "entries": entries, "invoices": invoices,
            "cash_bank": cash_bank, "taxes": taxes,
            "checks": self._checks(companies, date_from, date_to, cash_bank, invoices, taxes),
        }

    @api.model
    def get_move(self, move_id):
        self._check_user()
        move = self.env["account.move"].sudo().browse(int(move_id or 0)).exists()
        if not move or move.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("This entry is not available."))
        return {
            "name": move.name, "ref": move.ref or "", "date": fields.Date.to_string(move.date),
            "journal": move.journal_id.name,
            "lines": [{"account": l.account_id.display_name, "label": l.name or "", "partner": l.partner_id.name or "",
                       "debit": round(l.debit, 2), "credit": round(l.credit, 2)} for l in move.line_ids],
        }
