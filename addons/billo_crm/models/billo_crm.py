import csv
import io
from datetime import datetime, time, timedelta

import psycopg2.errors
import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError, ConcurrencyError, ValidationError

from .phone import format_phone, mask_phone, normalize_phone

TIMEZONE = "Asia/Tashkent"
PAID_STATES = ("paid", "done")
PAGE = 50
ACTIVE_DAYS = 30
EXPORT_LIMIT = 20000


class BilloCrm(models.AbstractModel):
    """Billo customers (B06).

    Customers are ``res.partner`` records without a company (shared by all
    branches) flagged ``billo_customer`` and unique by ``billo_phone``.
    Every method checks the Billo role first and then works with ``sudo()``
    on the fields it needs, so cashiers never read more than a short name
    and a masked phone.
    """

    _name = "billo.crm"
    _description = "Billo customers API"

    # ------------------------------------------------------------------
    # Rights
    # ------------------------------------------------------------------
    @api.model
    def _check_group(self, xmlid, message):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group(xmlid):
            raise AccessError(message)

    @api.model
    def _check_seller(self):
        self._check_group("billo_core.group_billo_cashier", self.env._("You are not allowed to work with customers."))

    @api.model
    def _check_manager(self):
        self._check_group("billo_core.group_billo_branch_manager",
                          self.env._("Only managers can open the customer list."))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _partners(self):
        return self.env["res.partner"].sudo().with_context(active_test=False)

    @api.model
    def _normalize(self, phone):
        e164 = normalize_phone(phone)
        if not e164:
            raise ValidationError(self.env._(
                "Enter a valid phone number, for example 93 123 45 67 or +998 93 123 45 67. "
                "Numbers of other countries need their code, for example +7."))
        return e164

    @api.model
    def _clean_name(self, name):
        name = " ".join((name or "").split())
        if not name:
            raise ValidationError(self.env._("Enter the customer's full name."))
        if len(name) > 100:
            raise ValidationError(self.env._("The name is too long."))
        return name

    @staticmethod
    def _short_name(name):
        """"Madina Ergasheva" -> "Madina E." (what a cashier sees)."""
        parts = (name or "").split()
        if len(parts) < 2:
            return name or ""
        return f"{parts[0]} {parts[1][0]}."

    @api.model
    def _bonus_balances(self, partners):
        """Bonus balance per partner id; filled by billo_loyalty (B08)."""
        return {}

    @api.model
    def _cashier_info(self, partner):
        bonus = self._bonus_balances(partner).get(partner.id)
        return {
            "id": partner.id,
            "name": self._short_name(partner.name),
            "phone": mask_phone(partner.billo_phone),
            "bonus": bonus,
        }

    @api.model
    def _create_customer(self, e164, name):
        """Insert one customer; a parallel insert of the same phone is retried."""
        try:
            with self.env.cr.savepoint():
                return self._partners().create({
                    "name": name,
                    "phone": format_phone(e164),
                    "billo_phone": e164,
                    "billo_customer": True,
                    "company_id": False,
                    "is_company": False,
                })
        except psycopg2.errors.UniqueViolation as error:
            # Another cash desk registered this number a moment ago: Odoo
            # retries the whole request, which then finds that customer.
            raise ConcurrencyError("Billo customer phone registered concurrently") from error

    # ------------------------------------------------------------------
    # Cash desk API (cashiers and managers)
    # ------------------------------------------------------------------
    @api.model
    def find_customer(self, phone):
        """Quick search by phone. Returns ``{"found": bool, "phone": ..., "customer": ...}``."""
        self._check_seller()
        e164 = self._normalize(phone)
        partner = self._partners().search([("billo_phone", "=", e164), ("active", "=", True)], limit=1)
        return {
            "found": bool(partner),
            "phone": format_phone(e164),
            "customer": self._cashier_info(partner) if partner else None,
        }

    @api.model
    def register_customer(self, phone, name):
        """Register a customer with phone and full name; an existing number returns that customer."""
        self._check_seller()
        e164 = self._normalize(phone)
        name = self._clean_name(name)
        # One registration per number at a time: a second cash desk retries
        # (new transaction) instead of failing on the unique index.
        self.env.cr.execute("SELECT pg_try_advisory_xact_lock(hashtext(%s))", [f"billo_phone:{e164}"])
        if not self.env.cr.fetchone()[0]:
            raise ConcurrencyError("Billo customer phone is being registered by another cash desk")
        partner = self._partners().search([("billo_phone", "=", e164)], limit=1)
        created = not partner
        if created:
            partner = self._create_customer(e164, name)
        elif not partner.active:
            partner.active = True
        return dict(self._cashier_info(partner), created=created)

    # ------------------------------------------------------------------
    # Customers page (managers)
    # ------------------------------------------------------------------
    @api.model
    def _purchases(self, partner_ids, since=None):
        """{partner_id: (count, total)} for paid orders of the active branches."""
        if not partner_ids:
            return {}
        domain = [
            ("partner_id", "in", list(partner_ids)),
            ("state", "in", PAID_STATES),
            ("company_id", "in", self.env.companies.ids),
        ]
        if since:
            domain.append(("date_order", ">=", since))
        rows = self.env["pos.order"].sudo()._read_group(domain, ["partner_id"], ["__count", "amount_total:sum"])
        return {partner.id: (count, total) for partner, count, total in rows}

    @api.model
    def _today_start_utc(self):
        tz = pytz.timezone(TIMEZONE)
        today = datetime.now(tz).date()
        return tz.localize(datetime.combine(today, time.min)).astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def _search_domain(self, query):
        domain = [("billo_customer", "=", True), ("active", "=", True)]
        query = (query or "").strip()
        if not query:
            return domain
        e164 = normalize_phone(query)
        digits = "".join(c for c in query if c.isdigit())
        if e164:
            return domain + [("billo_phone", "=", e164)]
        if len(digits) >= 3 and len(digits) == len(query.replace(" ", "").replace("+", "")):
            return domain + [("billo_phone", "like", digits)]
        return domain + [("name", "ilike", query)]

    @api.model
    def get_customers(self, query="", offset=0, limit=PAGE):
        self._check_manager()
        Partner = self._partners()
        domain = self._search_domain(query)
        limit = max(1, min(int(limit or PAGE), 200))
        offset = max(0, int(offset or 0))
        partners = Partner.search(domain, order="name, id", offset=offset, limit=limit)
        stats = self._purchases(partners.ids)
        bonus = self._bonus_balances(partners)
        currency = self.env.company.currency_id
        rows = []
        for partner in partners:
            count, total = stats.get(partner.id, (0, 0.0))
            rows.append({
                "id": partner.id,
                # Design: short names in the list, the full name in the card.
                "name": self._short_name(partner.name),
                "phone": mask_phone(partner.billo_phone),
                "purchases": count,
                "total": total,
                "bonus": bonus.get(partner.id),
            })
        base = [("billo_customer", "=", True), ("active", "=", True)]
        since = fields.Datetime.now() - timedelta(days=ACTIVE_DAYS)
        active = self.env["pos.order"].sudo()._read_group(
            [("partner_id.billo_customer", "=", True), ("state", "in", PAID_STATES),
             ("company_id", "in", self.env.companies.ids), ("date_order", ">=", since)],
            [], ["partner_id:count_distinct"])[0][0]
        all_bonus = self._bonus_balances(Partner.search(base))
        return {
            "customers": rows,
            "total": Partner.search_count(domain),
            "offset": offset,
            "limit": limit,
            "currency_id": currency.id,
            "kpi": {
                "total": Partner.search_count(base),
                "active": active,
                "new_today": Partner.search_count(base + [("create_date", ">=", self._today_start_utc())]),
                "bonus": sum(all_bonus.values()) if all_bonus else None,
            },
            "can_merge": self.env.user.has_group("billo_core.group_billo_network_head"),
        }

    @api.model
    def _customer(self, partner_id):
        partner = self._partners().browse(int(partner_id or 0)).exists()
        if not partner or not partner.billo_customer:
            raise ValidationError(self.env._("This customer does not exist."))
        return partner

    @api.model
    def get_customer(self, partner_id):
        """Profile and purchase history (only orders of the user's branches)."""
        self._check_manager()
        partner = self._customer(partner_id)
        orders = self.env["pos.order"].sudo().search([
            ("partner_id", "=", partner.id), ("state", "in", PAID_STATES),
            ("company_id", "in", self.env.companies.ids),
        ], order="date_order desc, id desc", limit=50)
        count, total = self._purchases([partner.id]).get(partner.id, (0, 0.0))
        return {
            "id": partner.id,
            "name": partner.name,
            "phone": format_phone(partner.billo_phone),
            "created": fields.Datetime.to_string(partner.create_date),
            "purchases": count,
            "total": total,
            "bonus": self._bonus_balances(partner).get(partner.id),
            "currency_id": self.env.company.currency_id.id,
            "orders": [{
                "id": o.id,
                "name": o.pos_reference or o.name,
                "date": fields.Datetime.to_string(o.date_order),
                "branch": o.company_id.name,
                "amount": o.amount_total,
                "currency_id": o.currency_id.id,
            } for o in orders],
        }

    @api.model
    def save_customer(self, partner_id, name, phone):
        """Add a customer from the page or change the name / phone (managers)."""
        self._check_manager()
        name = self._clean_name(name)
        e164 = self._normalize(phone)
        partner = self._customer(partner_id) if partner_id else self._partners()
        other = self._partners().search([("billo_phone", "=", e164), ("id", "!=", partner.id or 0)], limit=1)
        if other:
            raise ValidationError(self.env._(
                "The number %(phone)s already belongs to %(name)s. Open that customer or merge the two profiles.",
                phone=format_phone(e164), name=other.name))
        if partner:
            partner.write({"name": name, "phone": format_phone(e164), "billo_phone": e164})
        else:
            partner = self._create_customer(e164, name)
        return self.get_customer(partner.id)

    @api.model
    def merge_customers(self, keep_id, other_id):
        """Merge a duplicate into ``keep_id`` (network head): orders and bonus move, the duplicate goes."""
        self._check_group("billo_core.group_billo_network_head",
                          self.env._("Only the network head can merge customers."))
        keep = self._customer(keep_id)
        other = self._customer(other_id)
        if keep == other:
            raise ValidationError(self.env._("Choose two different customers."))
        other.billo_phone = False  # free the number before the merge
        self.env["base.partner.merge.automatic.wizard"].sudo()._merge([keep.id, other.id], keep, extra_checks=False)
        return self.get_customer(keep.id)

    @api.model
    def export_customers(self, query=""):
        """CSV of the customer list (managers), purchases of the active branches."""
        self._check_manager()
        partners = self._partners().search(self._search_domain(query), order="name, id", limit=EXPORT_LIMIT)
        stats = self._purchases(partners.ids)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow([self.env._("Customer"), self.env._("Phone"), self.env._("Purchases"), self.env._("Total purchases")])
        for partner in partners:
            count, total = stats.get(partner.id, (0, 0.0))
            writer.writerow([partner.name, format_phone(partner.billo_phone), count, f"{total:.2f}"])
        return out.getvalue()
