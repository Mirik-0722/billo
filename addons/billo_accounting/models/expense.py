from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, ValidationError

# Expense types offered to a new legal entity: (name, preferred account codes).
# The accountant confirms the accounts; the list can be extended on the page.
DEFAULT_TYPES = (
    ("rent", ("9420", "9430")), ("utilities", ("9420", "9430")), ("salary", ("9420", "9430")),
    ("transport", ("9410", "9430")), ("advertising", ("9410", "9430")), ("repair", ("9430", "9420")),
    ("communication", ("9420", "9430")), ("household", ("9420", "9430")), ("other", ("9430", "9420")),
)
MAX_ROWS = 200


class BilloExpenseType(models.Model):
    """What the money was spent on, in the owner's words (rent, salary…).

    Each type posts to one expense account, so the owner reads the expenses
    by type while the ledger keeps the chart of accounts of the accountant.
    """

    _name = "billo.expense.type"
    _description = "Billo expense type"
    _order = "sequence, id"

    name = fields.Char(required=True)
    account_id = fields.Many2one("account.account", "Expense account", required=True, ondelete="restrict")
    company_id = fields.Many2one("res.company", "Legal entity", required=True, index=True, ondelete="cascade")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    billo_expense_type_id = fields.Many2one(
        "billo.expense.type", "Billo: expense type", readonly=True, copy=False, index="btree_not_null", ondelete="restrict")
    billo_expense_new = fields.Boolean(
        "Billo: entered as an expense", readonly=True, copy=False,
        help="The line was entered on the Billo expenses page (not a cash movement of a cash desk).")
    billo_deposit_line_id = fields.Many2one(
        "account.bank.statement.line", "Billo: bank side of the cash deposit", readonly=True, copy=False,
        index="btree_not_null", ondelete="set null")


class BilloExpenses(models.AbstractModel):
    """Expenses paid from the cash or the bank account.

    An expense is a statement line of Odoo in the cash or bank journal with
    the expense account as its counterpart; Billo creates no entry of its
    own. Cash taken out of a cash desk is such a line already (Odoo makes
    it with the "cash out" of the cashier): the accountant only says what
    it was, an expense of some type or cash taken to the bank.
    """

    _inherit = "billo.accounting"

    # ---------------------------------------------------------------- scope
    @api.model
    def _expense_companies(self, company_id):
        self._check_user()
        allowed = self.env.user.company_ids
        if company_id:
            companies = allowed.filtered(lambda c: c.id == int(company_id))
            if not companies:
                raise AccessError(self.env._("This branch is not available."))
            return companies
        return allowed

    @api.model
    def _expense_accounts(self, root):
        return self.env["account.account"].sudo().with_company(root).search(
            [("account_type", "=", "expense"), ("company_ids", "in", root.ids)], order="code")

    @api.model
    def _expense_type_names(self):
        _ = self.env._
        return {
            "rent": _("Rent"), "utilities": _("Utilities"), "salary": _("Salary"),
            "transport": _("Transport and delivery"), "advertising": _("Advertising"),
            "repair": _("Repair and maintenance"), "communication": _("Communication and internet"),
            "household": _("Household goods and stationery"), "other": _("Other expenses"),
        }

    @api.model
    def _expense_types(self, root):
        """Types of the legal entity; the first call creates the starting list."""
        Type = self.env["billo.expense.type"].sudo()
        if not Type.with_context(active_test=False).search_count([("company_id", "=", root.id)], limit=1):
            accounts = {a.code: a for a in self._expense_accounts(root)}
            names = self._expense_type_names()
            values = []
            for sequence, (key, codes) in enumerate(DEFAULT_TYPES, start=1):
                account = next((accounts[c] for c in codes if c in accounts), None) or next(iter(accounts.values()), None)
                if account:
                    values.append({"name": names[key], "account_id": account.id, "company_id": root.id,
                                   "sequence": sequence * 10})
            Type.create(values)
        return Type.search([("company_id", "=", root.id)])

    @api.model
    def _expense_journals(self, companies, kinds=("cash", "bank")):
        """Cash and bank accounts money is paid from (no bonus and no wallet journals)."""
        skip = self._receipt_skip_journals() | self._receipt_transit_journals()
        return self.env["account.journal"].sudo().search([
            ("type", "in", kinds), ("company_id", "in", (companies | companies.sudo().root_id).ids),
            ("id", "not in", skip.ids), ("default_account_id", "!=", False)], order="type desc, company_id, sequence, id")

    @api.model
    def _expense_pending(self, companies, extra=None):
        """Cash taken out of the cash desks that nobody explained yet."""
        return self.env["account.bank.statement.line"].sudo().search([
            ("company_id", "in", companies.ids), ("is_reconciled", "=", False), ("amount", "<", 0),
            ("billo_expense_type_id", "=", False), ("billo_deposit_line_id", "=", False)] + (extra or []),
            order="date desc, id desc", limit=MAX_ROWS)

    # ---------------------------------------------------------------- page section
    @api.model
    def _expense_reason(self, line):
        """Odoo names a cash-out of a cash desk "<day>-<kind>-<reason>": the page shows the reason."""
        ref = line.payment_ref or ""
        prefix = f"{line.pos_session_id.name}-" if line.pos_session_id else ""
        if prefix and ref.startswith(prefix):
            reason = ref[len(prefix):].partition("-")[2].strip()
            return reason or ref
        return ref

    @api.model
    def _expense_row(self, line):
        deposit = line.billo_deposit_line_id
        return {
            "id": line.id, "date": fields.Date.to_string(line.date), "branch": line.company_id.name,
            "type": line.billo_expense_type_id.name or "", "account": line.billo_expense_type_id.account_id.code or "",
            "journal": line.journal_id.name, "bank": deposit.journal_id.name or "",
            "note": self._expense_reason(line), "amount": round(abs(line.amount), 2), "entry": line.move_id.name,
            "origin": "new" if line.billo_expense_new else "cash_out",
            "desk": line.pos_session_id.config_id.name or "",
        }

    @api.model
    def _expenses(self, companies, date_from, date_to):
        Line = self.env["account.bank.statement.line"].sudo()
        period = [("company_id", "in", companies.ids), ("date", ">=", date_from), ("date", "<=", date_to)]
        expenses = Line.search(period + [("billo_expense_type_id", "!=", False)], order="date desc, id desc", limit=MAX_ROWS)
        deposits = Line.search(period + [("billo_deposit_line_id", "!=", False)], order="date desc, id desc", limit=MAX_ROWS)
        groups = Line._read_group(period + [("billo_expense_type_id", "!=", False)], ["billo_expense_type_id"], ["amount:sum"])
        by_type = sorted(({"id": t.id, "name": t.name, "amount": round(-total, 2)} for t, total in groups),
                         key=lambda g: -g["amount"])
        entered = round(sum(g["amount"] for g in by_type), 2)
        ledger = self.env["account.move.line"].sudo()._read_group([
            ("company_id", "in", companies.ids), ("parent_state", "=", "posted"), ("date", ">=", date_from),
            ("date", "<=", date_to), ("account_id.account_type", "=", "expense")], [], ["balance:sum"])[0][0] or 0.0
        pending = self._expense_pending(companies)
        return {
            "rows": [self._expense_row(line) for line in expenses],
            "deposits": [self._expense_row(line) for line in deposits],
            "pending": [self._expense_row(line) for line in pending],
            "pending_total": round(-sum(pending.mapped("amount")), 2),
            "by_type": by_type, "entered": entered,
            # expense accounts also get entries of other documents (bank commission, supplier invoices)
            "other": round(ledger - entered, 2), "total": round(ledger, 2),
        }

    @api.model
    def get_expense_form(self, company_id):
        """Lists for the expense dialog: branches, types, accounts, cash and bank accounts."""
        companies = self._expense_companies(company_id)
        roots = companies.sudo().root_id
        root = roots[:1]
        journals = self._expense_journals(companies)
        return {
            "today": fields.Date.to_string(fields.Date.context_today(self)), "currency_id": root.currency_id.id,
            "branches": [{"id": c.id, "name": c.name, "root_id": c.sudo().root_id.id} for c in companies],
            "types": [{"id": t.id, "name": t.name, "account": t.account_id.code, "root_id": t.company_id.id}
                      for r in roots for t in self._expense_types(r)],
            "accounts": [{"id": a.id, "name": f"{a.code} {a.name}", "root_id": r.id}
                         for r in roots for a in self._expense_accounts(r)],
            # two cash accounts may bear one name: the code tells them apart
            "journals": [{"id": j.id, "name": j.name if journals.mapped("name").count(j.name) == 1 else f"{j.name} ({j.code})",
                          "kind": j.type, "company_id": j.company_id.id} for j in journals],
        }

    @api.model
    def get_data(self, company_id, period):
        data = super().get_data(company_id, period)
        companies, date_from, date_to = self._scope(company_id, period)
        data["expenses"] = self._expenses(companies, date_from, date_to)
        return data

    # ---------------------------------------------------------------- saving
    @api.model
    def _expense_type(self, root, vals):
        """The chosen type, or a new one made from ``type_name`` and ``account_id``."""
        _ = self.env._
        types = self._expense_types(root)
        if vals.get("type_id"):
            chosen = types.filtered(lambda t: t.id == int(vals["type_id"]))
            if not chosen:
                raise ValidationError(_("Choose the expense type."))
            return chosen
        name = " ".join((vals.get("type_name") or "").split())[:60]
        if len(name) < 2:
            raise ValidationError(_("Choose the expense type."))
        same = types.filtered(lambda t: t.name.lower() == name.lower())
        if same:
            return same[:1]
        account = self._expense_accounts(root).filtered(lambda a: a.id == int(vals.get("account_id") or 0))
        if not account:
            raise ValidationError(_("Choose the expense account of the new type."))
        return self.env["billo.expense.type"].sudo().create({
            "name": name, "account_id": account.id, "company_id": root.id,
            "sequence": max(types.mapped("sequence") or [0]) + 10})

    @api.model
    def _expense_note(self, vals, fallback):
        return " ".join((vals.get("note") or "").split())[:100] or fallback

    @api.model
    def save_expense(self, company_id, vals):
        """Enter an expense paid from a cash or bank account; Odoo posts the statement line."""
        vals = vals or {}
        _ = self.env._
        branch = self._expense_companies(vals.get("branch_id") or company_id)
        if len(branch) != 1:
            raise ValidationError(_("Choose the branch that bears the expense."))
        root = branch.sudo().root_id
        try:
            amount = root.currency_id.round(float(vals.get("amount") or 0))
            day = fields.Date.to_date(vals.get("date"))
            journal_id = int(vals.get("journal_id") or 0)
        except (TypeError, ValueError):
            raise ValidationError(_("Check the date and the amount.")) from None
        if amount <= 0:
            raise ValidationError(_("Enter the amount of the expense."))
        if not day or day > fields.Date.context_today(self):
            raise ValidationError(_("The date of the expense cannot be in the future."))
        journal = self._expense_journals(branch).filtered(lambda j: j.id == journal_id)
        if not journal:
            raise ValidationError(_("Choose the cash or bank account the expense was paid from."))
        expense_type = self._expense_type(root, vals)
        line = self.env["account.bank.statement.line"].sudo().with_company(branch).create({
            "journal_id": journal.id, "company_id": branch.id, "date": day, "amount": -amount,
            "payment_ref": self._expense_note(vals, expense_type.name),
            "counterpart_account_id": expense_type.account_id.id,
            "billo_expense_type_id": expense_type.id, "billo_expense_new": True,
        })
        return self._expense_row(line)

    @api.model
    def _set_counterpart(self, line, account):
        """Replace the "not explained yet" side of a statement line with ``account`` (False puts it back)."""
        if account is False:
            line.action_undo_reconciliation()
            return
        line.with_context(force_delete=True, skip_readonly_check=True).write({
            "line_ids": [Command.clear()] + [
                Command.create(values) for values in line._prepare_move_line_default_vals(counterpart_account_id=account.id)],
        })

    @api.model
    def assign_cash_out(self, company_id, line_id, vals):
        """Say what a cash-out of a cash desk was: an expense, or cash taken to the bank."""
        companies = self._expense_companies(company_id)
        vals = vals or {}
        _ = self.env._
        line = self._expense_pending(companies, [("id", "=", int(line_id or 0))])
        if not line:
            raise ValidationError(_("This cash movement is already explained or not available."))
        self.env.cr.execute("SELECT id FROM account_bank_statement_line WHERE id = %s FOR UPDATE NOWAIT", [line.id])
        root = line.company_id.sudo().root_id
        if vals.get("kind") == "deposit":
            bank = self._expense_journals(line.company_id, kinds=("bank",)).filtered(
                lambda j: j.id == int(vals.get("journal_id") or 0))
            transit = root.transfer_account_id
            if not bank:
                raise ValidationError(_("Choose the bank account the cash was taken to."))
            if not transit:
                raise ValidationError(_("The legal entity has no account for money in transit."))
            self._set_counterpart(line, transit)
            deposit = self.env["account.bank.statement.line"].sudo().with_company(line.company_id).create({
                "journal_id": bank.id, "company_id": line.company_id.id, "date": line.date, "amount": -line.amount,
                "payment_ref": _("Cash from the cash desk: %(ref)s", ref=line.payment_ref or line.move_id.name),
                "counterpart_account_id": transit.id,
            })
            line.billo_deposit_line_id = deposit
            if transit.reconcile:
                (line.line_ids | deposit.line_ids).filtered(lambda l: l.account_id == transit).reconcile()
        else:
            expense_type = self._expense_type(root, vals)
            self._set_counterpart(line, expense_type.account_id)
            line.billo_expense_type_id = expense_type
        return self._expense_row(line)

    @api.model
    def cancel_expense(self, company_id, line_id):
        """Take an expense or a deposit back. A cash-out of a cash desk waits for an explanation again."""
        companies = self._expense_companies(company_id)
        line = self.env["account.bank.statement.line"].sudo().search([
            ("id", "=", int(line_id or 0)), ("company_id", "in", companies.ids),
            "|", ("billo_expense_type_id", "!=", False), ("billo_deposit_line_id", "!=", False)])
        if not line:
            raise ValidationError(self.env._("This expense is not found."))
        deposit = line.billo_deposit_line_id
        if deposit:
            (line.line_ids | deposit.line_ids).remove_move_reconcile()
            deposit.action_undo_reconciliation()
            deposit.unlink()
        self._set_counterpart(line, False)
        if line.billo_expense_new:
            line.unlink()
        else:
            line.write({"billo_expense_type_id": False, "billo_deposit_line_id": False})
        return True
