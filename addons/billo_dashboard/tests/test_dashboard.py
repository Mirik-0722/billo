from datetime import datetime
from unittest.mock import patch

import pytz

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


@tagged("post_install", "-at_install", "billo")
class TestBilloDashboard(TestPoSCommon):
    @classmethod
    def _create_other_currency_config(cls):
        # TestPoSCommon needs product.product_category_services, which may have
        # been deleted in a client database copy. Recreate it inside the test
        # transaction only (rolled back after the test).
        if not cls.env.ref("product.product_category_services", raise_if_not_found=False):
            categ = cls.env["product.category"].create({"name": "Services (test)"})
            cls.env["ir.model.data"].create({
                "module": "product", "name": "product_category_services",
                "model": "product.category", "res_id": categ.id, "noupdate": True,
            })
        return super()._create_other_currency_config()

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids |= cls.env.ref("billo_core.group_billo_network_head")
        cls.config = cls.basic_config
        cls.warehouse = cls.config.picking_type_id.warehouse_id
        cls.diaper = cls.create_product("Taglik M", cls.categ_basic, 100, 60)

    def dashboard(self, user=None):
        Dashboard = self.env["billo.dashboard"]
        if user:
            Dashboard = Dashboard.with_user(user)
        return Dashboard.with_context(allowed_company_ids=[self.company.id])

    def _sell_and_refund(self):
        """100 received, 3 sold, 1 refunded against the original sale."""
        self.env["billo.inventory"].with_context(allowed_company_ids=[self.company.id]).create_receipt(
            self.warehouse.id, [{"product_id": self.diaper.id, "qty": 100}])
        self.open_new_session()
        sale = self._create_orders([{
            "pos_order_lines_ui_args": [(self.diaper, 3)],
            "payments": [(self.cash_pm1, 300)],
            "customer": self.customer,
            "uuid": "00100-010-0001",
        }])["00100-010-0001"]
        refund = self._create_orders([{
            "pos_order_lines_ui_args": [{
                "product": self.diaper, "quantity": -1,
                "refunded_orderline_id": sale.lines[0].id,
            }],
            "payments": [(self.cash_pm1, -100)],
            "uuid": "00100-010-0002",
        }])["00100-010-0002"]
        return sale, refund

    def test_sale_and_refund_figures(self):
        """T06 + dashboard: stock 98, refund linked, refund subtracted once."""
        sale, refund = self._sell_and_refund()
        self.assertEqual(refund.lines.refunded_orderline_id, sale.lines)
        self.assertEqual(refund.refunded_order_id, sale)
        self.assertEqual(self.diaper.with_context(warehouse_id=self.warehouse.id).qty_available, 98)

        data = self.dashboard().get_data(period="today")
        kpi = data["kpi"]
        self.assertAlmostEqual(kpi["sales"], 300)
        self.assertAlmostEqual(kpi["refunds"], 100)
        self.assertAlmostEqual(kpi["net"], 200)
        self.assertEqual(kpi["receipts"], 1)
        self.assertEqual(kpi["refund_receipts"], 1)
        self.assertAlmostEqual(kpi["average"], 300)
        self.assertEqual(kpi["new_customers"], 1)
        self.assertTrue(data["has_sales"])
        self.assertEqual(sum(p["amount"] for p in data["payments"]), 200)
        self.assertEqual({o["id"] for o in data["recent"]}, {sale.id, refund.id})
        branch = next(b for b in data["branches"] if b["id"] == self.company.id)
        self.assertAlmostEqual(branch["net"], 200)

        # cash desk filter and CSV export use the same figures
        data = self.dashboard().get_data(period="today", config_ids=[self.config.id])
        self.assertAlmostEqual(data["kpi"]["net"], 200)
        export = self.dashboard().export_csv(period="today")
        self.assertIn(sale.name, export["content"])
        self.assertTrue(export["content"].startswith("\ufeff"))

        # yesterday: nothing
        data = self.dashboard().get_data(period="yesterday")
        self.assertFalse(data["has_sales"])
        self.assertEqual(data["kpi"]["net"], 0)

    def test_order_drilldown(self):
        """Dashboard figures open inside Billo: order lists and receipt detail."""
        sale, refund = self._sell_and_refund()
        dash = self.dashboard()
        result = dash.get_orders(kind="sales", period="today")
        self.assertEqual([o["id"] for o in result["orders"]], [sale.id])
        self.assertEqual(result["total"], 1)
        result = dash.get_orders(kind="refunds", period="today")
        self.assertEqual([o["id"] for o in result["orders"]], [refund.id])
        result = dash.get_orders(kind="orders", company_id=self.company.id, period="today", limit=1)
        self.assertEqual(result["total"], 2)
        self.assertEqual(len(result["orders"]), 1)
        self.assertEqual(dash.get_orders(kind="orders", period="yesterday")["total"], 0)
        with self.assertRaises(ValidationError):
            dash.get_orders(kind="everything")
        other_company = self.env["res.company"].create({"name": "Drill-down other"})
        with self.assertRaises(AccessError):
            dash.get_orders(company_id=other_company.id)

        detail = dash.get_order(sale.id)
        self.assertEqual(len(detail["lines"]), 1)
        self.assertEqual(detail["lines"][0]["qty"], 3)
        self.assertAlmostEqual(sum(p["amount"] for p in detail["payments"]), 300)
        self.assertEqual([r["id"] for r in detail["refund_orders"]], [refund.id])
        detail = dash.get_order(refund.id)
        self.assertTrue(detail["is_refund"])
        self.assertEqual(detail["refunded_order"]["id"], sale.id)
        # an order of a company that is not active in the session is refused
        self.env.user.company_ids |= other_company
        with self.assertRaises(AccessError):
            self.env["billo.dashboard"].with_context(allowed_company_ids=[other_company.id]).get_order(sale.id)
        with self.assertRaises(ValidationError):
            dash.get_order("x")

    def test_draft_and_cancelled_orders_are_ignored(self):
        sale, refund = self._sell_and_refund()
        # Paid orders cannot be cancelled through the ORM; simulate the states.
        self.env.cr.execute("UPDATE pos_order SET state = 'cancel' WHERE id = %s", [sale.id])
        self.env.cr.execute("UPDATE pos_order SET state = 'draft' WHERE id = %s", [refund.id])
        self.env.invalidate_all()
        data = self.dashboard().get_data(period="today")
        self.assertEqual(data["kpi"]["receipts"], 0)
        self.assertEqual(data["kpi"]["refund_receipts"], 0)
        self.assertAlmostEqual(data["kpi"]["sales"], 0)
        self.assertAlmostEqual(data["kpi"]["refunds"], 0)

    def test_tashkent_day_boundaries(self):
        # 2026-03-10 01:00 in Tashkent is 2026-03-09 20:00 UTC
        fake_now = pytz.timezone("Asia/Tashkent").localize(datetime(2026, 3, 10, 1, 0))
        with patch("odoo.addons.billo_dashboard.models.billo_dashboard.datetime") as mock_dt:
            mock_dt.now.side_effect = lambda tz=None: fake_now.astimezone(tz) if tz else fake_now
            mock_dt.combine = datetime.combine
            first, last, start, end = self.dashboard()._period("today")
            self.assertEqual(str(first), "2026-03-10")
            self.assertEqual(start, datetime(2026, 3, 9, 19, 0))
            self.assertEqual(end, datetime(2026, 3, 10, 19, 0))
            first, last, _s, _e = self.dashboard()._period("week")
            self.assertEqual(str(first), "2026-03-09")  # Monday
            first, last, _s, _e = self.dashboard()._period("month")
            self.assertEqual(str(first), "2026-03-01")

    def test_custom_period_validation(self):
        with self.assertRaises(ValidationError):
            self.dashboard().get_data(period="custom", date_from="2026-02-01", date_to="2026-01-01")
        with self.assertRaises(ValidationError):
            self.dashboard().get_data(period="custom", date_from="2024-01-01", date_to="2026-01-01")
        with self.assertRaises(ValidationError):
            self.dashboard().get_data(period="custom")
        with self.assertRaises(ValidationError):
            self.dashboard().get_data(period="decade")

    def test_access(self):
        cashier = new_test_user(
            self.env, login="billo_dash_cashier", groups="billo_core.group_billo_cashier",
            company_id=self.company.id, company_ids=[self.company.id],
        )
        with self.assertRaises(AccessError):
            self.dashboard(cashier).get_data()
        accountant = new_test_user(
            self.env, login="billo_dash_accountant", groups="billo_core.group_billo_accountant",
            company_id=self.company.id, company_ids=[self.company.id],
        )
        self.assertIn("kpi", self.dashboard(accountant).get_data())
        other_company = self.env["res.company"].create({"name": "Dashboard other"})
        with self.assertRaises(AccessError):
            self.dashboard(accountant).get_data(company_ids=[other_company.id])
        with self.assertRaises(AccessError):
            self.dashboard().get_data(config_ids=[999999999])
