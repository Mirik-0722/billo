import csv
import io
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import float_compare

TIMEZONE = "Asia/Tashkent"
PERIODS = ("today", "yesterday", "week", "month", "custom")
MAX_RANGE_DAYS = 366
PAID_STATES = ("paid", "done")
EXPORT_LIMIT = 20000
ORDERS_PAGE = 20
ORDER_KINDS = {
    "orders": [],
    "sales": [("amount_total", ">", 0)],
    "refunds": [("amount_total", "<", 0)],
}


class BilloDashboard(models.AbstractModel):
    """Aggregates for the Billo dashboard.

    Definitions (documented in docs/dashboard.md):

    * Orders taken into account: POS orders in state ``paid`` or ``done``
      (draft and cancelled orders are excluded), ``date_order`` inside the
      period, computed in the Asia/Tashkent time zone.
    * Sales (gross) = sum of order lines with a positive quantity, taxes
      included (``price_subtotal_incl``).
    * Refunds = absolute sum of order lines with a negative quantity, taxes
      included. Exchanges (one order with returned and sold lines) are split
      correctly at line level, so a refund is subtracted exactly once.
    * Net sales = sales - refunds (= sum of all lines).
    * Receipts = number of orders with a positive total; refund receipts =
      orders with a negative total.
    * Average receipt = sales / receipts.
    * VAT = sum of (tax included - tax excluded) over all lines, reported
      separately; all amounts above include VAT.

    All queries run with the current user's rights: record rules (companies)
    apply before the filters requested by the browser, which are validated
    against the companies active in the session.
    """

    _name = "billo.dashboard"
    _description = "Billo dashboard"

    # ------------------------------------------------------------------
    # Filters
    # ------------------------------------------------------------------
    @api.model
    def _check_access(self):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_dashboard.group_billo_dashboard"):
            raise AccessError(self.env._("You do not have access to the dashboard."))

    @api.model
    def _period(self, period, date_from=None, date_to=None):
        """Return (first_day, last_day, utc_start, utc_end) for the period.

        ``utc_end`` is exclusive. Day boundaries are midnight in Tashkent.
        """
        if period not in PERIODS:
            raise ValidationError(self.env._("Unknown period."))
        tz = pytz.timezone(TIMEZONE)
        today = datetime.now(tz).date()
        if period == "today":
            first = last = today
        elif period == "yesterday":
            first = last = today - timedelta(days=1)
        elif period == "week":
            first, last = today - timedelta(days=today.weekday()), today
        elif period == "month":
            first, last = today.replace(day=1), today
        else:
            try:
                first = fields.Date.to_date(date_from)
                last = fields.Date.to_date(date_to)
            except (TypeError, ValueError):
                first = last = None
            if not first or not last:
                raise ValidationError(self.env._("Select the start and end dates."))
            if first > last:
                raise ValidationError(self.env._("The start date must be before the end date."))
            if (last - first).days >= MAX_RANGE_DAYS:
                raise ValidationError(self.env._("The period cannot be longer than one year."))

        def to_utc(day):
            return tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)

        return first, last, to_utc(first), to_utc(last + timedelta(days=1))

    @api.model
    def _configs(self, companies, config_ids):
        if not config_ids:
            return self.env["pos.config"]
        try:
            ids = {int(cid) for cid in config_ids}
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid cash desk identifier.")) from None
        configs = self.env["pos.config"].search([("id", "in", list(ids)), ("company_id", "in", companies.ids)])
        if len(configs) != len(ids):
            raise AccessError(self.env._("Access to this cash desk is not allowed."))
        return configs

    @api.model
    def _order_domain(self, companies, configs, start, end):
        domain = [
            ("state", "in", PAID_STATES),
            ("company_id", "in", companies.ids),
            ("date_order", ">=", fields.Datetime.to_string(start)),
            ("date_order", "<", fields.Datetime.to_string(end)),
        ]
        if configs:
            domain.append(("config_id", "in", configs.ids))
        return domain

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @api.model
    def get_filters(self):
        """Companies and cash desks the user may filter on."""
        self._check_access()
        companies = self.env.companies
        configs = self.env["pos.config"].search([("company_id", "in", companies.ids)], order="company_id, name")
        return {
            "companies": [{"id": c.id, "name": c.name} for c in companies],
            "configs": [{"id": c.id, "name": c.name, "company_id": c.company_id.id} for c in configs],
            "timezone": TIMEZONE,
            "today": fields.Date.to_string(datetime.now(pytz.timezone(TIMEZONE)).date()),
        }

    @api.model
    def get_data(self, period="today", date_from=None, date_to=None, company_ids=None, config_ids=None):
        self._check_access()
        companies = self.env["billo.workspace"]._billo_check_companies(company_ids)
        configs = self._configs(companies, config_ids)
        first, last, start, end = self._period(period, date_from, date_to)
        order_domain = self._order_domain(companies, configs, start, end)

        Order = self.env["pos.order"]
        Line = self.env["pos.order.line"]
        line_domain = [("order_id", "any", order_domain)]

        # --- line level: sales / refunds / VAT
        sales = refunds = tax = 0.0
        by_company = {c.id: {"id": c.id, "name": c.name, "sales": 0.0, "refunds": 0.0, "receipts": 0}
                      for c in companies}
        positive = Line._read_group(line_domain + [("qty", ">", 0)], ["company_id"],
                                    ["price_subtotal_incl:sum", "price_subtotal:sum"])
        negative = Line._read_group(line_domain + [("qty", "<", 0)], ["company_id"],
                                    ["price_subtotal_incl:sum", "price_subtotal:sum"])
        for company, incl, excl in positive:
            sales += incl
            tax += incl - excl
            if company.id in by_company:
                by_company[company.id]["sales"] += incl
        for company, incl, excl in negative:
            refunds += -incl
            tax += incl - excl
            if company.id in by_company:
                by_company[company.id]["refunds"] += -incl

        # --- order level: receipts
        receipts = 0
        for company, count in Order._read_group(order_domain + [("amount_total", ">", 0)], ["company_id"], ["__count"]):
            receipts += count
            if company.id in by_company:
                by_company[company.id]["receipts"] = count
        refund_receipts = Order.search_count(order_domain + [("amount_total", "<", 0)])

        # --- payments
        payments = [
            {"id": method.id, "name": method.name, "amount": amount, "count": count}
            for method, amount, count in self.env["pos.payment"]._read_group(
                [("pos_order_id", "any", order_domain)], ["payment_method_id"], ["amount:sum", "__count"],
                order="amount:sum desc",
            )
        ]

        # --- customers who bought for the first time in this period
        new_customers = self._new_customers(order_domain, start)

        # --- latest sales
        recent = Order.search(order_domain, order="date_order desc, id desc", limit=10)

        # --- previous period of the same length (KPI deltas, Figma "+12,4%")
        days = (last - first).days + 1
        prev_start = start - timedelta(days=days)
        prev_domain = self._order_domain(companies, configs, prev_start, start)
        prev_sales = Line._read_group(
            [("order_id", "any", prev_domain), ("qty", ">", 0)], [], ["price_subtotal_incl:sum"])[0][0] or 0.0
        prev_receipts = Order.search_count(prev_domain + [("amount_total", ">", 0)])
        previous = {
            "sales": prev_sales,
            "receipts": prev_receipts,
            "average": prev_sales / prev_receipts if prev_receipts else 0.0,
            "new_customers": self._new_customers(prev_domain, prev_start),
        }

        # --- daily net sales of the 7 days ending with the period (chart)
        tz = pytz.timezone(TIMEZONE)
        daily = []
        for offset in range(6, -1, -1):
            day = last - timedelta(days=offset)
            day_start = tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
            day_domain = self._order_domain(companies, configs, day_start, day_start + timedelta(days=1))
            amount = Line._read_group(
                [("order_id", "any", day_domain)], [], ["price_subtotal_incl:sum"])[0][0] or 0.0
            daily.append({"date": fields.Date.to_string(day), "weekday": day.weekday(), "net": amount})

        currencies = companies.currency_id
        net = sales - refunds
        branches = []
        for row in by_company.values():
            row["net"] = row["sales"] - row["refunds"]
            branches.append(row)
        branches.sort(key=lambda r: -r["net"])

        return {
            "period": {
                "key": period,
                "first": fields.Date.to_string(first),
                "last": fields.Date.to_string(last),
                "timezone": TIMEZONE,
            },
            "currency_id": currencies[:1].id,
            "mixed_currencies": len(currencies) > 1,
            "kpi": {
                "sales": sales,
                "refunds": refunds,
                "net": net,
                "receipts": receipts,
                "refund_receipts": refund_receipts,
                "average": sales / receipts if receipts else 0.0,
                "tax": tax,
                "new_customers": new_customers,
            },
            "previous": previous,
            "daily": daily,
            "low_threshold": float(self.env["ir.config_parameter"].sudo().get_param(
                "billo_inventory.low_stock_threshold", "5") or 5),
            "has_sales": bool(receipts or refund_receipts),
            "branches": branches,
            "payments": payments,
            "recent": [self._order_info(o) for o in recent],
            "low_stock": self._low_stock(companies),
        }

    @api.model
    def get_orders(self, kind="orders", company_id=None, offset=0, limit=ORDERS_PAGE, period="today",
                   date_from=None, date_to=None, company_ids=None, config_ids=None):
        """Orders behind a dashboard figure, for the Billo drill-down dialog.

        ``kind``: ``orders`` (all), ``sales`` (positive total) or ``refunds``
        (negative total). ``company_id`` narrows to one branch (bar chart).
        Same filters and access checks as :meth:`get_data`.
        """
        self._check_access()
        if kind not in ORDER_KINDS:
            raise ValidationError(self.env._("Unknown order list."))
        companies = self.env["billo.workspace"]._billo_check_companies(company_ids)
        if company_id:
            companies = self.env["billo.workspace"]._billo_check_companies([company_id])
        configs = self._configs(companies, config_ids)
        first, last, start, end = self._period(period, date_from, date_to)
        domain = self._order_domain(companies, configs, start, end) + ORDER_KINDS[kind]
        try:
            offset = max(0, int(offset or 0))
            limit = min(max(1, int(limit or ORDERS_PAGE)), 100)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid page.")) from None
        Order = self.env["pos.order"]
        orders = Order.search(domain, order="date_order desc, id desc", offset=offset, limit=limit)
        return {
            "orders": [self._order_info(o) for o in orders],
            "total": Order.search_count(domain),
            "offset": offset,
            "limit": limit,
            "currency_id": companies.currency_id[:1].id,
        }

    @api.model
    def get_order(self, order_id):
        """One receipt (lines, payments, refund links) for the drill-down dialog."""
        self._check_access()
        try:
            order_id = int(order_id)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid order.")) from None
        order = self.env["pos.order"].search([("id", "=", order_id), ("company_id", "in", self.env.companies.ids)])
        if not order:
            raise AccessError(self.env._("This order is not available."))
        info = self._order_info(order)
        info.update({
            "currency_id": order.currency_id.id,
            "cashier": order.user_id.name or "",
            "amount_tax": order.amount_tax,
            "lines": [{
                "id": line.id,
                "product": line.full_product_name or line.product_id.display_name,
                "qty": line.qty,
                "uom": line.product_uom_id.name or "",
                "price_unit": line.price_unit,
                "discount": line.discount,
                "total": line.price_subtotal_incl,
            } for line in order.lines],
            "payments": [{
                "id": payment.id,
                "method": payment.payment_method_id.name,
                "amount": payment.amount,
            } for payment in order.payment_ids],
            "refunded_order": (
                {"id": order.refunded_order_id.id, "name": order.refunded_order_id.name}
                if order.refunded_order_id else False
            ),
            "refund_orders": [
                {"id": o.id, "name": o.name}
                for o in order.lines.refund_orderline_ids.order_id
                if o.company_id in self.env.companies
            ],
        })
        return info

    @api.model
    def export_csv(self, period="today", date_from=None, date_to=None, company_ids=None, config_ids=None):
        """CSV of all orders of the period (same filters as get_data)."""
        self._check_access()
        companies = self.env["billo.workspace"]._billo_check_companies(company_ids)
        configs = self._configs(companies, config_ids)
        first, last, start, end = self._period(period, date_from, date_to)
        orders = self.env["pos.order"].search(
            self._order_domain(companies, configs, start, end), order="date_order, id", limit=EXPORT_LIMIT,
        )
        tz = pytz.timezone(TIMEZONE)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([
            self.env._("Date"), self.env._("Order"), self.env._("Receipt number"), self.env._("Branch"),
            self.env._("Cash desk"), self.env._("Customer"), self.env._("Total"), self.env._("VAT"),
            self.env._("Status"), self.env._("Refund"),
        ])
        for order in orders:
            local = pytz.utc.localize(order.date_order).astimezone(tz)
            writer.writerow([
                local.strftime("%Y-%m-%d %H:%M:%S"), order.name, order.pos_reference or "",
                order.company_id.name, order.config_id.name or "", order.partner_id.display_name or "",
                f"{order.amount_total:.2f}", f"{order.amount_tax:.2f}", order.state,
                "1" if float_compare(order.amount_total, 0.0, precision_digits=2) < 0 else "0",
            ])
        return {
            "filename": f"billo-sales-{first}-{last}.csv",
            # BOM so that Excel opens UTF-8 (Uzbek / Russian) correctly.
            "content": "\ufeff" + buffer.getvalue(),
            "truncated": len(orders) >= EXPORT_LIMIT,
        }

    # ------------------------------------------------------------------
    # Parts
    # ------------------------------------------------------------------
    @api.model
    def _order_info(self, order):
        return {
            "id": order.id,
            "name": order.name,
            "reference": order.pos_reference or "",
            "date": fields.Datetime.to_string(order.date_order),
            "company": order.company_id.name,
            "config": order.config_id.name or "",
            "partner": order.partner_id.display_name or "",
            "amount": order.amount_total,
            "payment": ", ".join(dict.fromkeys(order.payment_ids.payment_method_id.mapped("name"))),
            "state": order.state,
            "state_label": dict(order._fields["state"]._description_selection(self.env)).get(order.state, ""),
            "is_refund": float_compare(order.amount_total, 0.0, precision_digits=2) < 0,
        }

    @api.model
    def _new_customers(self, order_domain, start):
        partner_ids = {
            partner.id for partner, in self.env["pos.order"]._read_group(
                order_domain + [("partner_id", "!=", False)], ["partner_id"],
            )
        }
        if not partner_ids:
            return 0
        returning = {
            partner.id for partner, in self.env["pos.order"]._read_group(
                [("partner_id", "in", list(partner_ids)), ("state", "in", PAID_STATES),
                 ("date_order", "<", fields.Datetime.to_string(start))],
                ["partner_id"],
            )
        }
        return len(partner_ids - returning)

    @api.model
    def _low_stock(self, companies, limit=10):
        warehouses = self.env["stock.warehouse"].search([("company_id", "in", companies.ids)])
        if not warehouses:
            return []
        threshold = float(self.env["ir.config_parameter"].sudo().get_param(
            "billo_inventory.low_stock_threshold", "5") or 5)
        rows = []
        for warehouse in warehouses:
            groups = self.env["stock.quant"]._read_group(
                [("location_id", "child_of", warehouse.view_location_id.id),
                 ("location_id.usage", "=", "internal")],
                ["product_id"], ["quantity:sum", "reserved_quantity:sum"],
            )
            for product, quantity, reserved in groups:
                free = quantity - reserved
                if float_compare(free, threshold, precision_rounding=product.uom_id.rounding) <= 0:
                    rows.append({
                        "product_id": product.id,
                        "product": product.display_name,
                        "warehouse": warehouse.name,
                        "free": free,
                        "uom": product.uom_id.name,
                    })
        rows.sort(key=lambda r: r["free"])
        return rows[:limit]
