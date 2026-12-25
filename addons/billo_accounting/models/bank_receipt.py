from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

SUGGESTED_FEE = "9430"  # other operating expenses (l10n_uz): the bank and provider commission
AWAIT_DAYS = 3  # a card or wallet payment normally reaches the bank within this many days


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    billo_receipt_source_id = fields.Many2one(
        "account.journal", "Billo: payment type of the receipt", readonly=True, copy=False, index="btree_not_null",
        help="Set on a bank receipt entered in Billo: the journal of the card or wallet payments it settles.")
    billo_receipt_fee = fields.Float("Billo: commission of the receipt", readonly=True, copy=False)


class ResCompany(models.Model):
    _inherit = "res.company"

    billo_bank_fee_account_id = fields.Many2one(
        "account.account", "Bank commission account", check_company=True,
        help="Expense account of the commission of the bank terminal, Click and Payme.")


class BilloBankReceipt(models.AbstractModel):
    """Bank receipt: the money of card, Click and Payme sales that reached the bank account.

    A closed cash desk day leaves these sales on “Outstanding receipts”. A
    receipt is a bank statement line of Odoo: Dr bank (what came), Dr the
    commission, Cr outstanding receipts, matched with the payments of the
    days it covers. Billo only fills the statement line in.
    """

    _inherit = "billo.accounting"

    # ---------------------------------------------------------------- scope
    @api.model
    def _receipt_companies(self, company_id):
        self._check_user()
        allowed = self.env.user.company_ids
        if company_id:
            companies = allowed.filtered(lambda c: c.id == int(company_id))
            if not companies:
                raise AccessError(self.env._("This branch is not available."))
            return companies
        return allowed

    @api.model
    def _receipt_skip_journals(self):
        """Journals that are not money on the way to the bank (bonus points)."""
        Method = self.env["pos.payment.method"].sudo().with_context(active_test=False)
        if "billo_is_bonus" not in Method._fields:
            return self.env["account.journal"]
        return Method.search([("billo_is_bonus", "=", True)]).journal_id

    @api.model
    def _receipt_transit_journals(self):
        """Journals of the wallet providers (Click, Payme): the money leaves them for the bank account."""
        Method = self.env["pos.payment.method"].sudo().with_context(active_test=False)
        if "billo_pay_provider" not in Method._fields:
            return self.env["account.journal"]
        return Method.search([("billo_pay_provider", "!=", False)]).journal_id

    @api.model
    def _receipt_source_name(self, journal, lines):
        methods = lines.payment_id.pos_payment_method_id
        return ", ".join(dict.fromkeys(methods.mapped("name"))) or journal.name

    @api.model
    def _receipt_lines(self, companies, extra=None):
        """Not yet settled lines of the POS payments made through a bank journal."""
        domain = [
            ("company_id", "in", companies.ids), ("parent_state", "=", "posted"),
            ("payment_id.pos_session_id", "!=", False), ("journal_id.type", "=", "bank"),
            ("journal_id", "not in", self._receipt_skip_journals().ids),
            ("account_id.reconcile", "=", True), ("account_id.account_type", "not in", ("asset_receivable", "liability_payable")),
            ("reconciled", "=", False), ("amount_residual", "!=", 0),
        ]
        return self.env["account.move.line"].sudo().search(domain + (extra or []), order="date, id")

    @api.model
    def _receipt_bank_journals(self, companies):
        """Bank accounts the money can come to (a wallet journal only when there is no other)."""
        journals = self.env["account.journal"].sudo().search([
            ("type", "=", "bank"), ("company_id", "in", (companies | companies.sudo().root_id).ids),
            ("id", "not in", self._receipt_skip_journals().ids)], order="company_id, sequence, id")
        return (journals - self._receipt_transit_journals()) or journals

    @api.model
    def _receipt_fee_accounts(self, root):
        return self.env["account.account"].sudo().with_company(root).search(
            [("account_type", "in", ("expense", "expense_other")), ("company_ids", "in", root.ids)], order="code")

    # ---------------------------------------------------------------- page sections
    @api.model
    def _cash_bank(self, companies, date_from, date_to, limit=50):
        result = super()._cash_bank(companies, date_from, date_to, limit=limit)
        lines = self._receipt_lines(companies, [("date", "<=", date_to)])
        late = min(date_to, fields.Date.context_today(self)) - timedelta(days=AWAIT_DAYS)
        result["awaiting"] = round(sum(lines.mapped("amount_residual")), 2)
        result["awaiting_late"] = len(lines.filtered(lambda l: l.date <= late))
        return result

    @api.model
    def _checks(self, companies, date_from, date_to, cash_bank, invoices, taxes):
        checks = super()._checks(companies, date_from, date_to, cash_bank, invoices, taxes)
        _ = self.env._
        for check in checks:
            if check["key"] == "cash_bank":
                check["ok"] = check["ok"] and not cash_bank.get("awaiting_late")
                check["note"] = _("%(note)s; card and wallet sales waiting for the bank longer than %(days)s days: %(n)s",
                                  note=check["note"], days=AWAIT_DAYS, n=cash_bank.get("awaiting_late", 0))
        return checks

    # ---------------------------------------------------------------- page API
    @api.model
    def _receipt_row(self, line):
        session = line.payment_id.pos_session_id
        return {
            "id": line.id, "date": fields.Date.to_string(line.date), "name": session.name or line.move_id.name,
            "branch": line.company_id.name, "amount": round(line.amount_residual, 2),
        }

    @api.model
    def get_bank_receipts(self, company_id):
        companies = self._receipt_companies(company_id)
        roots = companies.sudo().root_id
        root = roots[:1]
        sources = []
        for journal, lines in self._receipt_lines(companies).grouped("journal_id").items():
            sources.append({
                "journal_id": journal.id, "name": self._receipt_source_name(journal, lines),
                "total": round(sum(lines.mapped("amount_residual")), 2),
                "rows": [self._receipt_row(line) for line in lines],
            })
        fee_accounts = self._receipt_fee_accounts(root)
        fee = root.billo_bank_fee_account_id or fee_accounts.filtered(lambda a: a.code == SUGGESTED_FEE)[:1]
        banks = self._receipt_bank_journals(companies)
        recent = self.env["account.bank.statement.line"].sudo().search([
            ("billo_receipt_source_id", "!=", False), ("company_id", "in", (companies | roots).ids)],
            order="date desc, id desc", limit=10)
        return {
            "sources": sources, "today": fields.Date.to_string(fields.Date.context_today(self)),
            "bank_journals": [{"id": j.id, "name": j.name} for j in banks],
            "bank_journal_id": banks.filtered(lambda j: j.company_id == root)[:1].id or banks[:1].id or False,
            "fee_accounts": [{"id": a.id, "name": f"{a.code} {a.name}"} for a in fee_accounts],
            "fee_account_id": fee.id or False,
            "currency_id": root.currency_id.id, "await_days": AWAIT_DAYS,
            "recent": [{
                "id": r.id, "date": fields.Date.to_string(r.date),
                "bank": r.journal_id.name, "ref": r.payment_ref or "", "amount": round(r.amount, 2),
                "fee": round(r.billo_receipt_fee, 2), "entry": r.move_id.name,
            } for r in recent],
        }

    @api.model
    def get_data(self, company_id, period):
        data = super().get_data(company_id, period)
        data["bank_receipts"] = self.get_bank_receipts(company_id)
        return data

    @api.model
    def save_bank_receipt(self, company_id, vals):
        """Enter what the bank paid for the chosen days of one payment type."""
        companies = self._receipt_companies(company_id)
        vals = vals or {}
        _ = self.env._
        try:
            ids = [int(i) for i in vals.get("line_ids") or []]
            amount = float(vals.get("amount") or 0)
            day = fields.Date.to_date(vals.get("date"))
        except (TypeError, ValueError):
            raise ValidationError(_("Check the date and the amount.")) from None
        lines = self._receipt_lines(companies, [("id", "in", ids)])
        if not ids or len(lines) != len(set(ids)):
            raise ValidationError(_("Choose the days the bank paid for. The list has changed: open it again."))
        source = lines.journal_id
        root = lines.company_id.root_id
        if len(source) != 1 or len(root) != 1:
            raise ValidationError(_("One receipt covers one payment type of one legal entity."))
        currency = root.currency_id
        gross = currency.round(sum(lines.mapped("amount_residual")))
        amount = currency.round(amount)
        if not day or day > fields.Date.context_today(self):
            raise ValidationError(_("The date of the receipt cannot be in the future."))
        if gross <= 0:
            raise ValidationError(_("The chosen days give nothing to receive."))
        if amount <= 0 or amount > gross:
            raise ValidationError(_("The received amount must be above 0 and not above the sales of the chosen days."))
        fee = currency.round(gross - amount)
        bank = self._receipt_bank_journals(companies).filtered(lambda j: j.id == int(vals.get("bank_journal_id") or 0))
        if not bank or bank.company_id.root_id != root or not bank.default_account_id:
            raise ValidationError(_("Choose the bank account the money came to."))
        fee_account = self._receipt_fee_accounts(root).filtered(lambda a: a.id == int(vals.get("fee_account_id") or 0))
        if fee and not fee_account:
            raise ValidationError(_("Choose the expense account of the commission."))
        ref = (vals.get("ref") or "").strip()[:100]
        kind = self._receipt_source_name(source, lines)
        label = _("%(kind)s receipt", kind=kind) + (f" · {ref}" if ref else "")
        commands = [(0, 0, {"name": label, "account_id": bank.default_account_id.id, "debit": amount, "credit": 0.0})]
        for account, group in lines.grouped("account_id").items():
            part = currency.round(sum(group.mapped("amount_residual")))
            commands.append((0, 0, {"name": label, "account_id": account.id,
                                    "debit": -part if part < 0 else 0.0, "credit": part if part > 0 else 0.0}))
        if fee:
            commands.append((0, 0, {"name": _("%(kind)s commission", kind=kind),
                                    "account_id": fee_account.id, "debit": fee, "credit": 0.0}))
        statement_line = self.env["account.bank.statement.line"].sudo().with_company(bank.company_id).create({
            "journal_id": bank.id, "date": day, "payment_ref": label, "amount": amount,
            "billo_receipt_source_id": source.id, "billo_receipt_fee": fee, "line_ids": commands,
        })
        for account, group in lines.grouped("account_id").items():
            (statement_line.line_ids.filtered(lambda l: l.account_id == account) | group).reconcile()
        if fee_account and root.billo_bank_fee_account_id != fee_account:
            root.billo_bank_fee_account_id = fee_account
        return {"id": statement_line.id, "entry": statement_line.move_id.name, "gross": gross, "amount": amount, "fee": fee}

    @api.model
    def cancel_bank_receipt(self, company_id, statement_line_id):
        """Take a wrongly entered receipt back: the days wait for the bank again."""
        companies = self._receipt_companies(company_id)
        statement_line = self.env["account.bank.statement.line"].sudo().search([
            ("id", "=", int(statement_line_id or 0)), ("billo_receipt_source_id", "!=", False),
            ("company_id", "in", (companies | companies.sudo().root_id).ids)])
        if not statement_line:
            raise ValidationError(self.env._("This receipt is not found."))
        statement_line.action_undo_reconciliation()
        statement_line.unlink()
        return True
