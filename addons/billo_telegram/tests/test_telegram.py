import json
import logging
import uuid
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models import transport

TOKEN_A = "123456789:" + "A" * 35
TOKEN_B = "987654321:" + "B" * 35


@tagged("post_install", "-at_install", "billo")
class TestBilloTelegram(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["pos.session"].search([("state", "!=", "closed")]).write({"state": "closed"})
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create({"name": "Telegram branch B", "currency_id": cls.company_a.currency_id.id})
        companies = [cls.company_a.id, cls.company_b.id]
        cls.head = new_test_user(cls.env, login="billo_tg_head", groups="billo_core.group_billo_network_head",
                                 company_id=cls.company_a.id, company_ids=companies)
        cls.cashier = new_test_user(cls.env, login="billo_tg_cashier", groups="billo_core.group_billo_cashier",
                                    company_id=cls.company_a.id, company_ids=[cls.company_a.id])
        cls.desks = {}
        for key, company in (("a", cls.company_a), ("b", cls.company_b)):
            warehouse = cls.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
            desk = cls.env["billo.pos"].with_user(cls.head).with_context(allowed_company_ids=companies).save_cash_desk(
                False, {"name": f"TG desk {key}", "company_id": company.id, "warehouse_id": warehouse.id})
            cls.desks[key] = cls.env["pos.config"].browse(desk["id"])
        cls.settings = cls.env["billo.telegram.settings"].with_user(cls.head).with_context(allowed_company_ids=companies)
        cls.settings.save_bot(cls.company_a.id, {"token": TOKEN_A, "chat_id": "-1001111111111"})
        cls.settings.save_bot(cls.company_b.id, {"token": TOKEN_B, "chat_id": "-1002222222222", "lang": "ru_RU"})
        cls.partner = cls.env["res.partner"].create({"name": "TG Mijoz", "phone": "+998901234567"})
        cls.product = cls.env["product.product"].create({
            "name": "TG taglik", "type": "consu", "list_price": 100000, "available_in_pos": True,
            "taxes_id": [(5, 0, 0)], "company_id": False})

    def sell(self, key="a", total=150000):
        desk = self.desks[key]
        session = desk.current_session_id or self.env["pos.session"].create({"config_id": desk.id, "user_id": self.cashier.id})
        cash = desk.payment_method_ids.filtered("is_cash_count")[:1]
        order = self.env["pos.order"].create({
            "session_id": session.id, "partner_id": self.partner.id,
            "lines": [(0, 0, {"product_id": self.product.id, "qty": total / 100000, "price_unit": 100000,
                              "price_subtotal": total, "price_subtotal_incl": total})],
            "amount_total": total, "amount_tax": 0, "amount_paid": 0, "amount_return": 0, "uuid": str(uuid.uuid4()),
        })
        order.add_payment({"pos_order_id": order.id, "amount": total + 10000, "payment_method_id": cash.id})
        order.add_payment({"pos_order_id": order.id, "amount": -10000, "payment_method_id": cash.id, "is_change": True})
        order._process_saved_order(False)
        return order

    def message(self, order):
        return self.env["billo.telegram.message"].search([("order_id", "=", order.id)])

    def test_branch_message_goes_to_its_chat(self):
        sent = []
        with patch.object(transport, "send_message", side_effect=lambda t, c, x: sent.append((t, c, x)) or "77"):
            msg_a = self.message(self.sell("a"))
            msg_b = self.message(self.sell("b"))
            (msg_a | msg_b)._send()
        self.assertEqual(msg_a.state, "sent")
        self.assertEqual(msg_b.state, "sent")
        chats = {c: (t, x) for t, c, x in sent}
        self.assertEqual(chats["-1001111111111"][0], TOKEN_A, "A order → A chat with the A bot")
        self.assertEqual(chats["-1002222222222"][0], TOKEN_B)
        text_a = chats["-1001111111111"][1]
        for part in ("TG desk a", "150 000", self.company_a.name):
            self.assertIn(part, text_a)
        self.assertNotIn("901234567", text_a, "no customer phone")
        self.assertIn("сум", chats["-1002222222222"][1], "Russian chat gets Russian text")

    def test_queue_in_sale_transaction_and_once(self):
        order = self.sell()
        message = self.message(order)
        self.assertEqual(message.state, "queued", "queued with the sale, sent later")
        order._process_saved_order(False)
        self.assertEqual(len(self.message(order)), 1)

    def test_telegram_down_keeps_the_sale(self):
        with patch.object(transport, "send_message", side_effect=transport.TelegramError("Bad Gateway")):
            order = self.sell()
            message = self.message(order)
            message._send()
        self.assertEqual(order.state, "paid")
        self.assertEqual(message.state, "retry")
        self.assertTrue(message.next_try)
        # retries up to the limit, then "not sent"
        with patch.object(transport, "send_message", side_effect=transport.TelegramError("Bad Gateway")):
            for _ in range(6):
                if message.state != "retry":
                    break
                message._post({"next_try": False})
                message._send()
        self.assertEqual(message.state, "failed")
        with patch.object(transport, "send_message", return_value="9"):
            self.settings.resend(message.id)
        self.assertEqual(message.state, "sent")

    def test_permanent_error_and_lost_answer(self):
        with patch.object(transport, "send_message", side_effect=transport.TelegramError("chat not found", permanent=True)):
            message = self.message(self.sell())
            message._send()
        self.assertEqual(message.state, "failed")
        self.assertEqual(message.attempts, 1)
        with patch.object(transport, "send_message", side_effect=transport.TelegramTimeout("timeout")):
            lost = self.message(self.sell())
            lost._send()
        self.assertEqual(lost.state, "retry")
        self.assertTrue(lost.possible_duplicate, "a lost answer is marked as a possible duplicate")

    def test_token_is_never_shown_or_logged(self):
        settings = self.settings.get_settings()
        self.assertNotIn(TOKEN_A, json.dumps(settings))
        bot = next(c for c in settings["companies"] if c["id"] == self.company_a.id)["bot"]
        self.assertTrue(bot["has_token"])
        with self.assertRaises(AccessError):
            self.env["billo.telegram.bot"].with_user(self.head).search([]).read(["token"])
        with self.assertLogs("odoo.addons.billo_telegram", level=logging.INFO) as logs:
            with patch.object(transport, "send_message", side_effect=transport.TelegramError("Unauthorized", permanent=True)):
                self.message(self.sell())._send()
        self.assertNotIn(TOKEN_A, "\n".join(logs.output))

    def test_transport_hides_token_on_errors(self):
        import requests

        with patch.object(requests, "post", side_effect=requests.ConnectionError(f"https://api.telegram.org/bot{TOKEN_A}/x")):
            with self.assertRaises(transport.TelegramError) as error:
                transport.send_message(TOKEN_A, "-100", "x")
        self.assertNotIn(TOKEN_A, str(error.exception))

    def test_admin_actions_and_rights(self):
        with patch.object(transport, "get_chat", return_value="Baby Shop A"):
            self.assertEqual(self.settings.check_chat(self.company_a.id)["title"], "Baby Shop A")
        with patch.object(transport, "send_message", return_value="5"):
            self.assertEqual(self.settings.send_test(self.company_a.id)["state"], "sent")
        with self.assertRaises(ValidationError):
            self.settings.save_bot(self.company_a.id, {"token": "not-a-token", "chat_id": "-100123"})
        with self.assertRaises(ValidationError):
            self.settings.save_bot(self.company_a.id, {"chat_id": "abc"})
        with self.assertRaises(AccessError):
            self.env["billo.telegram.settings"].with_user(self.cashier).get_settings()
        with self.assertRaises(UserError):
            self.message(self.sell()).write({"state": "sent"})

    def test_test_database_never_sends(self):
        Message = self.env["billo.telegram.message"]
        with patch("odoo.addons.billo_telegram.models.telegram.odoo_module.current_test", False), \
                patch.object(type(self.env["ir.config_parameter"]), "get_param", return_value="true"):
            self.assertTrue(Message._blocked(), "a neutralized database is detected")
        message = self.message(self.sell())
        with patch.object(type(Message), "_blocked", return_value=True), \
                patch.object(transport, "send_message", side_effect=AssertionError("must not send")):
            message._send()
        self.assertEqual(message.state, "blocked")
