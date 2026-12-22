import base64
import binascii
import csv
import io
import re

from odoo import api, models
from odoo.exceptions import AccessError, UserError, ValidationError

from odoo.addons.billo_core.models.billo_request import billo_try_lock, billo_unique_guard

IMPORT_MAX_BYTES = 5 * 1024 * 1024
IMPORT_MAX_ROWS = 5000
PREVIEW_ROWS = 200

# Accepted column titles (compared lower-case, apostrophes and spaces
# normalised). Uzbek, Russian and English titles of the Billo template.
COLUMN_ALIASES = {
    "name": ("name", "product", "product name", "nomi", "mahsulot", "mahsulot nomi", "nomlanishi",
             "название", "наименование", "товар"),
    "barcode": ("barcode", "ean", "shtrix-kod", "shtrix kod", "shtrixkod", "штрихкод", "штрих-код", "штрих код"),
    "default_code": ("code", "internal reference", "reference", "sku", "artikul", "kod", "артикул", "код"),
    "list_price": ("price", "sale price", "sales price", "narx", "narxi", "sotuv narxi", "цена", "цена продажи"),
    "standard_price": ("cost", "tannarx", "tannarxi", "kirim narxi", "себестоимость", "закупочная цена"),
    "category": ("category", "kategoriya", "категория"),
    "uom": ("unit", "uom", "unit of measure", "o'lchov birligi", "birlik", "единица", "единица измерения", "ед. изм."),
    "billo_mxik_code": ("mxik", "mxik kodi", "ikpu", "икпу", "мхик"),
    "billo_package_code": ("package code", "qadoq kodi", "код упаковки"),
}
ALIAS_TO_FIELD = {alias: field for field, aliases in COLUMN_ALIASES.items() for alias in aliases}
APOSTROPHES = re.compile(r"[\u2018\u2019\u02bb\u02bc`´]")


def _norm_header(value):
    value = APOSTROPHES.sub("'", str(value or "")).strip().lower()
    return re.sub(r"\s+", " ", value.rstrip(":*").strip())


def _cell_text(value):
    """Cell value as text. Integral numbers lose their ``.0`` (Excel barcodes)."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


class BilloCatalog(models.AbstractModel):
    """Product import from an Excel / CSV file, inside Billo.

    Same validation as the quick form. Rows are matched on the barcode:
    a known barcode updates that product (empty cells are left untouched),
    otherwise a new product is created. Nothing is written in preview mode.
    """

    _inherit = "billo.catalog"

    # ------------------------------------------------------------------ file
    @api.model
    def _import_read_rows(self, filename, content):
        try:
            data = base64.b64decode(content or "", validate=True)
        except (binascii.Error, ValueError):
            raise ValidationError(self.env._("The file could not be read.")) from None
        if not data:
            raise ValidationError(self.env._("The file is empty."))
        if len(data) > IMPORT_MAX_BYTES:
            raise ValidationError(self.env._("The file is too large (max. 5 MB)."))
        name = (filename or "").lower()
        if name.endswith(".xlsx"):
            return self._import_read_xlsx(data)
        if name.endswith((".csv", ".txt")):
            return self._import_read_csv(data)
        raise ValidationError(self.env._("Use an Excel (.xlsx) or CSV file."))

    @api.model
    def _import_read_xlsx(self, data):
        try:
            import openpyxl  # noqa: PLC0415 - optional dependency of Odoo
        except ImportError:
            raise UserError(self.env._("Excel files are not supported on this server: use CSV.")) from None
        try:
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 - any parsing error means a bad file
            raise ValidationError(self.env._("The Excel file could not be read.")) from None
        sheet = book.worksheets[0]
        rows = []
        for row in sheet.iter_rows(values_only=True):
            rows.append([_cell_text(v) for v in row])
            if len(rows) > IMPORT_MAX_ROWS + 1:
                break
        book.close()
        return rows

    @api.model
    def _import_read_csv(self, data):
        for encoding in ("utf-8-sig", "cp1251"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValidationError(self.env._("The CSV file must be saved as UTF-8."))
        first_line = text.split("\n", 1)[0]
        delimiter = max((";", ",", "\t"), key=first_line.count)
        rows = []
        for row in csv.reader(io.StringIO(text), delimiter=delimiter):
            rows.append([c.strip() for c in row])
            if len(rows) > IMPORT_MAX_ROWS + 1:
                break
        return rows

    # --------------------------------------------------------------- parsing
    @api.model
    def _import_parse_number(self, value, label):
        text = re.sub(r"[\s\u00a0\u202f']", "", value)
        if "," in text and "." in text:
            text = text.replace(",", "")
        text = text.replace(",", ".")
        return self._parse_price(text, label)

    @api.model
    def _import_lookup(self, model, value, label, cache):
        key = (model, value.lower())
        if key not in cache:
            Model = self.env[model]
            records = Model.search([("name", "=ilike", value)], limit=2)
            if not records and model == "product.category":
                records = Model.search([("complete_name", "=ilike", value)], limit=2)
            if not records:
                cache[key] = self.env._("%(field)s “%(value)s” was not found.", field=label, value=value)
            elif len(records) > 1:
                cache[key] = self.env._("%(field)s “%(value)s” is ambiguous.", field=label, value=value)
            else:
                cache[key] = records.id
        return cache[key]

    @api.model
    def _import_row_values(self, cells, columns, cache):
        raw = {field: (cells[i] if i < len(cells) else "") for i, field in columns.items()}
        vals = {}
        for field in ("name", "barcode", "default_code", "billo_mxik_code", "billo_package_code"):
            if raw.get(field):
                vals[field] = raw[field]
        if raw.get("list_price"):
            vals["list_price"] = self._import_parse_number(raw["list_price"], self.env._("Sale price"))
        if raw.get("standard_price"):
            vals["standard_price"] = self._import_parse_number(raw["standard_price"], self.env._("Cost"))
        if raw.get("category"):
            found = self._import_lookup("product.category", raw["category"], self.env._("Category"), cache)
            if isinstance(found, str):
                raise ValidationError(found)
            vals["categ_id"] = found
        if raw.get("uom"):
            found = self._import_lookup("uom.uom", raw["uom"], self.env._("Unit of measure"), cache)
            if isinstance(found, str):
                raise ValidationError(found)
            vals["uom_id"] = found
        return vals

    # ------------------------------------------------------------------- API
    @api.model
    def import_products(self, filename, content, dry_run=True, skip_errors=False, request_key=None):
        """Check (``dry_run``) or import products from an Excel / CSV file.

        :return: dict with the recognised columns, one entry per row
                 (``create`` / ``update`` / ``error`` / ``skip``) and totals.
        """
        self._workspace()
        Template = self.env["product.template"]
        can_create = Template.has_access("create")
        can_write = Template.has_access("write")
        if not (can_create or can_write):
            raise AccessError(self.env._("You are not allowed to import products."))
        Request = self.env["billo.request"]
        if not dry_run:
            previous = Request._billo_lookup(request_key, "product.import")
            if previous is not None:
                return {"done": True, "duplicate_request": True, "summary": {"imported": len(previous)}}

        rows = self._import_read_rows(filename, content)
        rows = [r for r in rows if any(c for c in r)]
        if not rows:
            raise ValidationError(self.env._("The file is empty."))
        if len(rows) - 1 > IMPORT_MAX_ROWS:
            raise ValidationError(self.env._("Too many rows: at most %s products per file.", IMPORT_MAX_ROWS))
        header, body = rows[0], rows[1:]
        columns, ignored = {}, []
        for index, title in enumerate(header):
            field = ALIAS_TO_FIELD.get(_norm_header(title))
            if field and field not in columns.values():
                columns[index] = field
            elif title:
                ignored.append(title)
        if "standard_price" in columns.values() and not self._can_see_cost():
            index = next(i for i, f in columns.items() if f == "standard_price")
            ignored.append(header[index])
            del columns[index]
        fields_found = set(columns.values())
        if not fields_found & {"name", "barcode"}:
            raise ValidationError(self.env._(
                "The first row must contain column titles, at least “Name” or “Barcode”. "
                "Download the template to see the expected columns."))

        Product = self.env["product.product"].with_context(active_test=False)
        cache, seen, results = {}, {}, []
        for number, cells in enumerate(body, start=2):
            entry = {"line": number, "name": "", "barcode": "", "action": "error", "message": ""}
            try:
                vals = self._import_row_values(cells, columns, cache)
                entry["name"] = vals.get("name", "")
                barcode = self._normalize_barcode(vals.get("barcode"))
                entry["barcode"] = barcode or ""
                if barcode:
                    if barcode in seen:
                        raise ValidationError(self.env._(
                            "Barcode repeated in the file (row %s).", seen[barcode]))
                    seen[barcode] = number
                product = Product.search([("barcode", "=", barcode)], limit=1) if barcode else Product
                if product:
                    if not can_write:
                        raise AccessError(self.env._("You are not allowed to change products."))
                    values = self._prepare_vals(vals, product=product.product_tmpl_id)
                    values.pop("barcode", None)
                    entry.update(action="update", product_id=product.id, name=entry["name"] or product.display_name)
                else:
                    if not can_create:
                        raise AccessError(self.env._("You are not allowed to create products."))
                    values = self._prepare_vals(vals)
                    self._check_barcode_free(values.get("barcode"))
                    entry["action"] = "create"
                entry["values"] = values
            except (ValidationError, AccessError, UserError) as error:
                entry["action"] = "error"
                entry["message"] = str(error.args[0]) if error.args else str(error)
            results.append(entry)

        summary = {
            "create": sum(1 for r in results if r["action"] == "create"),
            "update": sum(1 for r in results if r["action"] == "update"),
            "error": sum(1 for r in results if r["action"] == "error"),
        }
        response = {
            "columns": sorted(fields_found),
            "ignored_columns": ignored,
            "summary": summary,
            "total": len(results),
            "done": False,
        }
        if dry_run:
            # Errors first, so they are visible in the preview.
            ordered = sorted(results, key=lambda r: r["action"] != "error")
            response["rows"] = [{k: v for k, v in r.items() if k != "values"} for r in ordered[:PREVIEW_ROWS]]
            return response
        if summary["error"] and not skip_errors:
            raise ValidationError(self.env._("The file has %s rows with errors. Fix them or skip them.",
                                              summary["error"]))

        reservation = Request._billo_begin(request_key, "product.import", "product.product")
        products = Product.browse()
        for barcode in sorted(seen):
            billo_try_lock(self.env, f"billo.barcode:{barcode}")
        with billo_unique_guard(self.env):
            for entry in results:
                if entry["action"] == "create":
                    products |= self._create_from_values(entry["values"])
                elif entry["action"] == "update":
                    product = Product.browse(entry["product_id"])
                    self._write_values(product, entry["values"])
                    products |= product
        reservation._billo_done(products)
        summary["imported"] = len(products)
        response.update(done=True, duplicate_request=False, summary=summary)
        return response
