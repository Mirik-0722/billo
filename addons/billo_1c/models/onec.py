import base64
import csv
import hashlib
import io
import zipfile

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

INVOICE_TYPES = ("out_invoice", "out_refund", "in_invoice", "in_refund")


class ResCompany(models.Model):
    _inherit = "res.company"

    billo_1c_config = fields.Char("1C configuration", default="1C:Buxgalteriya (O‘zbekiston)")
    billo_1c_version = fields.Char("1C version")
    billo_1c_master = fields.Selection([("billo", "Billo"), ("1c", "1C")], "Main system for accounting", default="1c")


class BilloOnecPackage(models.Model):
    """Exchange package for 1C (immutable except its status)."""

    _name = "billo.onec.package"
    _description = "Billo 1C exchange package"
    _order = "id desc"

    name = fields.Char(required=True, readonly=True)
    external_id = fields.Char(required=True, readonly=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True, ondelete="restrict")
    period = fields.Char(required=True, readonly=True)
    version = fields.Integer(required=True, readonly=True, default=1)
    fmt = fields.Selection([("csv", "CSV")], "Format", default="csv", required=True, readonly=True)
    content_hash = fields.Char(readonly=True)
    moves = fields.Integer("Entries", readonly=True)
    move_lines = fields.Integer("Entry lines", readonly=True)
    invoices = fields.Integer(readonly=True)
    cash_bank = fields.Integer("Cash and bank lines", readonly=True)
    debit = fields.Float(readonly=True)
    credit = fields.Float(readonly=True)
    state = fields.Selection([
        ("prepared", "Prepared"), ("downloaded", "Downloaded"), ("imported", "Imported into 1C"),
        ("superseded", "Replaced by a newer version"),
    ], default="prepared", required=True, readonly=True)
    note = fields.Char(readonly=True)
    data = fields.Binary(attachment=True, readonly=True)
    user_id = fields.Many2one("res.users", "Prepared by", readonly=True, ondelete="set null")

    _external_unique = models.UniqueIndex("(external_id)", "This package already exists.")
    _version_unique = models.UniqueIndex("(company_id, period, version)", "This package version already exists.")

    def write(self, vals):
        if not self.env.context.get("billo_1c_post"):
            raise UserError(self.env._("Exchange packages cannot be changed."))
        return super().write(vals)

    def unlink(self):
        raise UserError(self.env._("Exchange packages cannot be deleted."))

    # ---------------------------------------------------------------- content
    @api.model
    def _ext(self, kind, record_id):
        """Stable ID of a row: the same record always has the same ID in 1C."""
        uuid = self.env["ir.config_parameter"].sudo().get_param("database.uuid", "")[:8]
        return f"billo-{uuid}-{kind}-{record_id}"

    @api.model
    def _csv(self, header, rows):
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
        writer.writerow(header)
        writer.writerows(rows)
        return "\ufeff" + buffer.getvalue()

    @api.model
    def _content(self, company, date_from, date_to):
        Line = self.env["account.move.line"].sudo()
        lines = Line.search([("company_id", "=", company.id), ("parent_state", "=", "posted"),
                             ("date", ">=", date_from), ("date", "<=", date_to)], order="date, move_id, id")
        entries = [[
            self._ext("line", l.id), self._ext("move", l.move_id.id), l.move_id.name, fields.Date.to_string(l.date),
            l.journal_id.code, l.account_id.code, l.account_id.name, l.partner_id.vat or "", l.partner_id.name or "",
            (l.name or "").replace("\n", " ")[:200], f"{l.debit:.2f}", f"{l.credit:.2f}", l.currency_id.name,
        ] for l in lines]
        invoices = self.env["account.move"].sudo().search([
            ("company_id", "=", company.id), ("move_type", "in", INVOICE_TYPES), ("state", "=", "posted"),
            ("date", ">=", date_from), ("date", "<=", date_to)], order="date, id")
        invoice_rows = [[
            self._ext("move", m.id), m.name, fields.Date.to_string(m.invoice_date or m.date), m.move_type,
            m.partner_id.vat or "", m.partner_id.name or "", f"{m.amount_untaxed:.2f}", f"{m.amount_tax:.2f}",
            f"{m.amount_total:.2f}", m.currency_id.name,
        ] for m in invoices]
        journals = self.env["account.journal"].sudo().search(
            [("type", "in", ("cash", "bank")), ("company_id", "in", (company | company.root_id).ids)])
        cash_lines = lines.filtered(lambda l: l.account_id in journals.default_account_id)
        cash_rows = [[
            self._ext("line", l.id), fields.Date.to_string(l.date), l.journal_id.code, l.journal_id.type,
            l.move_id.ref or l.move_id.name, "in" if l.balance > 0 else "out", f"{abs(l.balance):.2f}",
        ] for l in cash_lines]
        head = [company.name, company.vat or "", fields.Date.to_string(date_from), fields.Date.to_string(date_to)]
        files = {
            "entries.csv": self._csv(["external_id", "move_external_id", "move", "date", "journal", "account",
                                      "account_name", "partner_tin", "partner", "label", "debit", "credit",
                                      "currency"], entries),
            "invoices.csv": self._csv(["external_id", "number", "date", "type", "partner_tin", "partner",
                                       "untaxed", "tax", "total", "currency"], invoice_rows),
            "cash_bank.csv": self._csv(["external_id", "date", "journal", "journal_type", "document", "direction",
                                        "amount"], cash_rows),
        }
        digest = hashlib.sha256("|".join(head + [files[k] for k in sorted(files)]).encode()).hexdigest()
        return {
            "files": files, "hash": digest, "moves": len(lines.move_id), "move_lines": len(lines),
            "invoices": len(invoices), "cash_bank": len(cash_lines),
            "debit": round(sum(lines.mapped("debit")), 2), "credit": round(sum(lines.mapped("credit")), 2),
        }

    @api.model
    def _zip(self, package_values, files):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            manifest = self._csv(["package", "external_id", "company", "tin", "period", "version", "entries",
                                  "entry_lines", "invoices", "cash_bank", "debit", "credit", "hash"], [[
                package_values["name"], package_values["external_id"], package_values["company"],
                package_values["tin"], package_values["period"], package_values["version"], package_values["moves"],
                package_values["move_lines"], package_values["invoices"], package_values["cash_bank"],
                f"{package_values['debit']:.2f}", f"{package_values['credit']:.2f}", package_values["hash"]]])
            archive.writestr("package.csv", manifest)
            for name, content in files.items():
                archive.writestr(name, content)
        return buffer.getvalue()

    # ---------------------------------------------------------------- API
    @api.model
    def _check_accountant(self):
        self.env["billo.accounting"]._check_user()

    @api.model
    def _company(self, company_id):
        company = self.env.user.company_ids.filtered(lambda c: c.id == int(company_id or 0))
        if not company:
            raise ValidationError(self.env._("Choose one branch (STIR) for the 1C exchange."))
        return company.sudo()

    def _info(self):
        self.ensure_one()
        return {
            "id": self.id, "name": self.name, "external_id": self.external_id, "company": self.company_id.name,
            "period": self.period, "version": self.version, "fmt": "CSV", "state": self.state,
            "state_label": dict(self._fields["state"]._description_selection(self.env)).get(self.state), "moves": self.moves,
            "move_lines": self.move_lines, "invoices": self.invoices, "cash_bank": self.cash_bank,
            "debit": self.debit, "credit": self.credit, "note": self.note or "",
            "date": fields.Datetime.to_string(self.create_date), "user": self.user_id.name or "",
            "url": f"/billo/1c/package/{self.id}",
        }

    @api.model
    def get_exchange(self, company_id, period):
        self._check_accountant()
        companies, date_from, date_to = self.env["billo.accounting"]._scope(company_id or False, period)
        packages = self.sudo().search([("company_id", "in", companies.ids)], limit=30)
        preview = None
        if company_id:
            content = self._content(companies, date_from, date_to)
            preview = {k: content[k] for k in ("moves", "move_lines", "invoices", "cash_bank", "debit", "credit")}
        company = companies if len(companies) == 1 else None
        return {
            "preview": preview, "packages": [p._info() for p in packages],
            "settings": {"config": company.billo_1c_config or "", "version": company.billo_1c_version or "",
                         "master": company.billo_1c_master or "1c"} if company else None,
        }

    @api.model
    def prepare(self, company_id, period):
        """Prepare (or return the existing) package of a company and month."""
        self._check_accountant()
        company = self._company(company_id)
        _companies, date_from, date_to = self.env["billo.accounting"]._scope(company.id, period)
        content = self._content(company, date_from, date_to)
        if abs(content["debit"] - content["credit"]) > 0.01:
            raise ValidationError(self.env._("Debit and credit of the period differ: the package is not prepared."))
        self.env.cr.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"billo_1c:{company.id}:{period}"])
        last = self.sudo().search([("company_id", "=", company.id), ("period", "=", period)], order="version desc", limit=1)
        if last and last.content_hash == content["hash"] and last.state != "superseded":
            return dict(last._info(), repeated=True)
        version = (last.version or 0) + 1
        uuid = self.env["ir.config_parameter"].sudo().get_param("database.uuid", "")[:8]
        values = {
            "name": f"1C-{period}-{company.id}-v{version}", "external_id": f"billo-{uuid}-1c-{company.id}-{period}-v{version}",
            "company": company.name, "tin": company.vat or "", "period": period, "version": version, **content,
        }
        package = self.sudo().create({
            "name": values["name"], "external_id": values["external_id"], "company_id": company.id, "period": period,
            "version": version, "content_hash": content["hash"], "moves": content["moves"],
            "move_lines": content["move_lines"], "invoices": content["invoices"], "cash_bank": content["cash_bank"],
            "debit": content["debit"], "credit": content["credit"], "user_id": self.env.uid,
            "data": base64.b64encode(self._zip(values, content["files"])),
        })
        older = self.sudo().search([("company_id", "=", company.id), ("period", "=", period), ("id", "!=", package.id),
                                    ("state", "in", ("prepared", "downloaded"))])
        older.with_context(billo_1c_post=True).write({"state": "superseded", "note": package.name})
        return package._info()

    @api.model
    def mark_imported(self, package_id, note):
        self._check_accountant()
        if not self.env.user.has_group("billo_core.group_billo_accountant"):
            raise AccessError(self.env._("Only the accountant confirms the import into 1C."))
        package = self.sudo().browse(int(package_id or 0)).exists()
        if not package or package.company_id not in self.env.user.company_ids:
            raise UserError(self.env._("Package not found."))
        if package.state not in ("prepared", "downloaded"):
            raise UserError(self.env._("Only a current package can be marked as imported."))
        package.with_context(billo_1c_post=True).write({"state": "imported", "note": (note or "").strip()[:200]})
        return package._info()

    @api.model
    def save_settings(self, company_id, vals):
        self._check_accountant()
        company = self._company(company_id)
        vals = vals or {}
        company.write({
            "billo_1c_config": (vals.get("config") or "")[:80], "billo_1c_version": (vals.get("version") or "")[:40],
            "billo_1c_master": vals.get("master") if vals.get("master") in ("billo", "1c") else "1c",
        })
        return True

    def _download(self):
        """ZIP of the package for the current user (marks it downloaded)."""
        self.ensure_one()
        self._check_accountant()
        if self.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("Package not found."))
        if self.state == "prepared":
            self.sudo().with_context(billo_1c_post=True).write({"state": "downloaded"})
        return base64.b64decode(self.sudo().data or b"")
