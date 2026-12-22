import uuid
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "billo")
class TestBilloLoyalty(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create({"name": "Bonus branch B", "currency_id": cls.company_a.currency_id.id})
        cls.company_c = cls.env["res.company"].create({"name": "Bonus branch C", "currency_id": cls.company_a.currency_id.id})
        companies = [cls.company_a.id, cls.company_b.id, cls.company_c.id]
        cls.head = new_test_user(cls.env, login="billo_bonus_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company_a.id, company_ids=companies)
        cls.manager = new_test_user(cls.env, login="billo_bonus_manager", groups="billo_core.group_billo_branch_manager",
                                    company_id=cls.company_a.id, company_ids=[cls.company_a.id])
        cls.cashiers = {}
        cls.desks = {}
        for key, company in (("a", cls.company_a), ("b", cls.company_b), ("c", cls.company_c)):
            cls.cashiers[key] = new_test_user(cls.env, login=f"billo_bonus_cashier_{key}",
                                              groups="billo_core.group_billo_cashier",
                                              company_id=company.id, company_ids=[company.id])
            warehouse = cls.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
            desk = cls.env["billo.pos"].with_user(cls.head).with_context(allowed_company_ids=companies).save_cash_desk(
                False, {"name": f"Bonus desk {key}", "company_id": company.id, "warehouse_id": warehouse.id})
            cls.desks[key] = cls.env["pos.config"].browse(desk["id"])
        cls.partner = cls.env["res.partner"].create({"name": "Bonus Mijoz", "billo_phone": "+998901112233"})
        cls.product = cls.env["product.product"].create({
            "name": "Bonus taglik", "type": "consu", "list_price": 100000, "available_in_pos": True,
            "taxes_id": [(5, 0, 0)], "company_id": False})
        cls.rule = cls.env.ref("billo_loyalty.loyalty_rule")
        cls.rule.write({"enabled": True, "accrual_percent": 2.0, "point_value": 1.0, "min_order": 0,
                        "max_redeem_percent": 50.0, "expiry_days": 365, "rounding": "1",
                        "excluded_categ_ids": [(5, 0, 0)], "excluded_product_ids": [(5, 0, 0)]})

    # ---------------------------------------------------------------- helpers
    def api(self, user):
        return self.env["billo.loyalty"].with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def session(self, key):
        desk = self.desks[key]
        return desk.current_session_id or self.env["pos.session"].create(
            {"config_id": desk.id, "user_id": self.cashiers[key].id})

    def methods(self, key):
        methods = self.desks[key].payment_method_ids
        return methods.filtered("is_cash_count")[:1], methods.filtered("billo_is_bonus")[:1]

    def sell(self, key, total, bonus=0, partner=None, order_uuid=None, refund_of=None):
        """A saved, paid POS order (refund when ``refund_of``)."""
        session = self.session(key)
        cash, bonus_method = self.methods(key)
        sign = -1 if refund_of else 1
        line = {"product_id": self.product.id, "qty": sign * (abs(total) / 100000), "price_unit": 100000,
                "price_subtotal": sign * abs(total), "price_subtotal_incl": sign * abs(total)}
        if refund_of:
            line["refunded_orderline_id"] = refund_of.lines[0].id
        order = self.env["pos.order"].create({
            "session_id": session.id, "partner_id": (partner or self.partner).id,
            "lines": [(0, 0, line)], "amount_total": sign * abs(total), "amount_tax": 0,
            "amount_paid": 0, "amount_return": 0, "uuid": order_uuid or str(uuid.uuid4()),
        })
        if bonus:
            order.add_payment({"pos_order_id": order.id, "amount": sign * bonus, "payment_method_id": bonus_method.id})
        order.add_payment({"pos_order_id": order.id, "amount": sign * (abs(total) - bonus), "payment_method_id": cash.id})
        order._process_saved_order(False)
        return order

    def account(self, partner=None):
        return self.env["billo.loyalty.account"].search([("partner_id", "=", (partner or self.partner).id)])

    # ---------------------------------------------------------------- tests
    def test_every_desk_gets_the_bonus_method(self):
        for key in ("a", "b", "c"):
            self.assertTrue(self.desks[key].payment_method_ids.filtered("billo_is_bonus"), key)

    def test_one_balance_for_the_network(self):
        """Acceptance: 10 000 earned in A, 4 000 spent in B → 6 000 visible in C."""
        self.sell("a", 500000)
        self.assertEqual(self.account().balance, 10000, "2% of 500 000")
        pos_b = self.api(self.cashiers["b"])
        info_b = pos_b.pos_info(self.partner.id, self.desks["b"].id)
        self.assertEqual(info_b["available"], 10000)
        order_uuid = str(uuid.uuid4())
        reserve = pos_b.reserve(self.partner.id, 4000, order_uuid, self.desks["b"].id, 100000)
        self.assertEqual(reserve["points"], 4000)
        self.assertEqual(pos_b.pos_info(self.partner.id, self.desks["b"].id)["available"], 6000, "reserved")
        order_b = self.sell("b", 100000, bonus=4000, order_uuid=order_uuid)
        info_c = self.api(self.cashiers["c"]).pos_info(self.partner.id, self.desks["c"].id)
        # 6 000 left + 2% of the 96 000 paid with money
        self.assertEqual(info_c["balance"], 6000 + 1920)
        self.assertEqual(info_c["available"], 6000 + 1920)
        redeem = self.env["billo.loyalty.move"].search([("pos_order_id", "=", order_b.id), ("kind", "=", "redeem")])
        self.assertEqual((redeem.points, redeem.hold, redeem.company_id), (-4000, -4000, self.company_b))
        self.assertEqual(self.env["billo.loyalty.move"].browse(reserve["reserve_id"]).reserve_state, "redeemed")
        self.assertEqual(self.account().hold, 0)

    def test_two_desks_cannot_spend_the_same_points(self):
        """Acceptance (sequential part; scripts/loyalty_concurrency.mjs runs it in parallel)."""
        self.sell("a", 500000)
        first = self.api(self.cashiers["a"]).reserve(self.partner.id, 8000, str(uuid.uuid4()), self.desks["a"].id, 100000)
        self.assertEqual(first["points"], 8000)
        with self.assertRaises(UserError):
            self.api(self.cashiers["b"]).reserve(self.partner.id, 8000, str(uuid.uuid4()), self.desks["b"].id, 100000)
        self.assertEqual(self.account().hold, 8000)

    def test_reserve_rules_and_release(self):
        self.sell("a", 500000)
        api = self.api(self.cashiers["a"])
        order_uuid = str(uuid.uuid4())
        with self.assertRaises(ValidationError):
            api.reserve(self.partner.id, 6000, order_uuid, self.desks["a"].id, 10000)  # > 50% of the check
        api.reserve(self.partner.id, 3000, order_uuid, self.desks["a"].id, 10000)
        api.reserve(self.partner.id, 5000, order_uuid, self.desks["a"].id, 10000)  # replaces the first
        self.assertEqual(self.account().hold, 5000)
        api.release(self.partner.id, order_uuid, self.desks["a"].id)
        self.assertEqual(self.account().hold, 0)
        kinds = self.env["billo.loyalty.move"].search([("order_uuid", "=", order_uuid)]).mapped("kind")
        self.assertEqual(sorted(kinds), ["release", "release", "reserve", "reserve"])
        # a forgotten reservation is released by the scheduled job
        api.reserve(self.partner.id, 2000, order_uuid, self.desks["a"].id, 10000)
        self.env.cr.execute("UPDATE billo_loyalty_move SET create_date = create_date - interval '2 hours' "
                            "WHERE order_uuid = %s AND kind = 'reserve'", (order_uuid,))
        self.env["billo.loyalty.move"].invalidate_model(["create_date"])
        self.env["billo.loyalty"]._cron_maintenance()
        self.assertEqual(self.account().hold, 0)
        with self.assertRaises(AccessError):
            self.api(self.cashiers["a"]).reserve(self.partner.id, 1000, order_uuid, self.desks["b"].id, 10000)

    def test_booked_once(self):
        order = self.sell("a", 100000)
        self.assertEqual(self.account().balance, 2000)
        order.sudo().billo_loyalty_done = False
        self.env["billo.loyalty"]._book_order(order)
        self.env["billo.loyalty"]._cron_maintenance()
        self.assertEqual(self.account().balance, 2000, "a re-sent sale is booked once")
        self.assertEqual(order.billo_bonus_earned, 2000)

    def test_return(self):
        self.sell("a", 1000000)  # 20 000 points
        sale_uuid = str(uuid.uuid4())
        self.api(self.cashiers["a"]).reserve(self.partner.id, 20000, sale_uuid, self.desks["a"].id, 100000)
        sale = self.sell("a", 100000, bonus=20000, order_uuid=sale_uuid)  # earns 2% of 80 000 = 1 600
        self.assertEqual(self.account().balance, 1600)
        # half of the sale comes back: 10 000 bonus back, 800 accrued taken
        self.sell("a", 50000, bonus=10000, refund_of=sale)
        self.assertEqual(self.account().balance, 1600 + 10000 - 800)
        # the other half: the rest; never more than spent / accrued
        self.sell("a", 50000, bonus=10000, refund_of=sale)
        self.assertEqual(self.account().balance, 1600 + 20000 - 1600)
        reasons = self.env["billo.loyalty.move"].search([("origin_order_id", "=", sale.id)]).mapped("reason")
        self.assertEqual(sorted(set(reasons)), ["return of accrued bonus", "return of spent bonus"])

    def test_spent_points_of_a_returned_sale(self):
        """Accrued points already spent: the balance goes negative (rule to confirm)."""
        sale = self.sell("a", 500000)  # 10 000
        order_uuid = str(uuid.uuid4())
        self.api(self.cashiers["a"]).reserve(self.partner.id, 10000, order_uuid, self.desks["a"].id, 20000)
        self.sell("a", 20000, bonus=10000, order_uuid=order_uuid)  # + 200
        self.sell("a", 500000, refund_of=sale)
        self.assertEqual(self.account().balance, 200 - 10000)

    def test_rules(self):
        self.rule.write({"min_order": 50000, "rounding": "100", "excluded_product_ids": [(5, 0, 0)]})
        self.sell("a", 40000)
        self.assertFalse(self.account().balance, "below the minimal check")
        self.sell("a", 160000)  # 3 200 → rounded to 100: 3 200
        self.assertEqual(self.account().balance, 3200)
        self.rule.excluded_product_ids = [(4, self.product.product_tmpl_id.id)]
        self.sell("a", 160000)
        self.assertEqual(self.account().balance, 3200, "excluded product")
        self.rule.write({"excluded_product_ids": [(5, 0, 0)], "enabled": False})
        self.sell("a", 160000)
        self.assertEqual(self.account().balance, 3200, "program off")
        with self.assertRaises(UserError):
            self.api(self.cashiers["a"]).reserve(self.partner.id, 1000, str(uuid.uuid4()), self.desks["a"].id, 100000)

    def test_expiry(self):
        self.sell("a", 500000)  # 10 000
        order_uuid = str(uuid.uuid4())
        self.api(self.cashiers["a"]).reserve(self.partner.id, 3000, order_uuid, self.desks["a"].id, 10000)
        self.sell("a", 10000, bonus=3000, order_uuid=order_uuid)  # + 140, expires later
        self.env.cr.execute("UPDATE billo_loyalty_move SET expire_date = %s WHERE account_id = %s AND kind = 'accrual' "
                            "AND points = 10000", (fields.Date.today() - timedelta(days=1), self.account().id))
        self.env["billo.loyalty.move"].invalidate_model(["expire_date"])
        self.env["billo.loyalty"]._cron_expire()
        self.env["billo.loyalty"]._cron_expire()  # once a day only
        self.assertEqual(self.account().balance, 140, "7 000 unspent of the old 10 000 expired")

    def test_immutable_ledger(self):
        self.sell("a", 100000)
        move = self.env["billo.loyalty.move"].search([("partner_id", "=", self.partner.id)], limit=1)
        with self.assertRaises(UserError):
            move.write({"points": 99999})
        with self.assertRaises(UserError):
            move.unlink()
        with self.assertRaises(UserError):
            self.account().write({"balance": 1})

    def test_page_and_rights(self):
        def earned_a(data):
            return sum(r["earned"] for r in data["branches"] if r["company_id"] == self.company_a.id)

        before = self.api(self.manager).get_dashboard()
        self.sell("a", 100000)
        data = self.api(self.manager).get_dashboard()
        self.assertEqual(data["kpi"]["earned"] - before["kpi"]["earned"], 2000)
        self.assertEqual(earned_a(data) - earned_a(before), 2000)
        self.assertFalse(data["can_edit"])
        with self.assertRaises(AccessError):
            self.api(self.manager).save_rule({"accrual_percent": 5})
        with self.assertRaises(AccessError):
            self.api(self.cashiers["a"]).get_dashboard()
        saved = self.api(self.head).save_rule({"accrual_percent": 3, "rounding": "10"})
        self.assertEqual(saved["accrual_percent"], 3)
        with self.assertRaises(ValidationError):
            self.api(self.head).save_rule({"accrual_percent": 300})
        customer = self.api(self.manager).get_customer("90 111 22 33")
        self.assertEqual(customer["balance"], 2000)
        self.assertEqual(self.env["billo.crm"]._bonus_balances(self.partner)[self.partner.id], 2000)
        with self.assertRaises(AccessError):
            self.api(self.manager).adjust(self.partner.id, 100, "gift", "k1")
        after = self.api(self.head).adjust(self.partner.id, 500, "birthday gift", "k1")
        self.api(self.head).adjust(self.partner.id, 500, "birthday gift", "k1")  # repeated request
        self.assertEqual(after["balance"], 2500)
        self.assertEqual(self.account().balance, 2500)
        with self.assertRaises(UserError):
            self.api(self.head).adjust(self.partner.id, -9000, "too much", "k2")
