import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import balance_checkout as checkout
import notification_bot as bot


class BalanceCheckoutTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(bot, "DATA", root))
        stack.enter_context(patch.object(bot, "DATABASE", root / "notifications.sqlite3"))
        self.telegram = stack.enter_context(patch.object(bot, "telegram"))
        self.api = stack.enter_context(patch.object(bot, "store_request"))
        bot.setup()
        bot.subscribe(12, True, "ar")
        self.pid = "gpt"
        self.token = bot.inventory_product_token(self.pid)
        self.oid = "19ac6fdb-4b8f-4e32-82c4-f1b28882b2d3"
        self.product = {"name": ["المنتج", "Product"], "desc": ["الوصف", "Description"], "category": "gpt",
                        "price": 5.49, "checkout_stock": 1}
        self.catalog = {"products": {self.pid: self.product}}
        self.quote = {"id": self.oid, "product_id": self.pid, "name": self.product["name"],
                      "price_cents": 549, "stock": 1, "balance_cents": 650, "missing_cents": 0}

    def click(self, value, *, chat_type="private", chat_id=12, message_id=24):
        bot.process_update({"callback_query": {
            "id": "callback", "from": {"id": 12}, "data": value,
            "message": {"chat": {"id": chat_id, "type": chat_type}, "message_id": message_id},
        }})

    def test_sufficient_balance_shows_amounts_and_confirmation_without_client_price(self):
        self.api.side_effect = [(200, self.catalog), (200, self.quote)]
        self.click(checkout.PREFIX + "open:" + self.token)
        self.api.assert_called_with(checkout.ENDPOINT, {"operation": "prepare", "telegram_id": "12", "product_id": "gpt"})
        message = self.telegram.call_args.kwargs
        for amount in ("$5.49", "$6.50", "$1.01"):
            self.assertIn(amount, message["text"])
        self.assertEqual([b["text"] for b in message["reply_markup"]["inline_keyboard"][0]],
                         ["تأكيد الشراء ✅", "إلغاء ❌"])

    def test_insufficient_balance_opens_existing_topup_and_returns_using_current_database_values(self):
        self.api.side_effect = [(200, self.catalog),
                                (200, {**self.quote, "balance_cents": 100, "missing_cents": 449}),
                                (200, self.catalog),
                                (200, {**self.quote, "price_cents": 599, "balance_cents": 750})]
        self.click(checkout.PREFIX + "open:" + self.token)
        info = self.telegram.call_args.kwargs
        self.assertIn("$4.49", info["text"])
        topup = info["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        self.assertEqual(topup, bot.EXTERNAL_PAYMENT_MENU)
        self.click(topup)
        customer_payment_callbacks = self.telegram.call_args.kwargs["reply_markup"]["inline_keyboard"]
        for key, _, _ in bot.EXTERNAL_PAYMENT_METHODS:
            self.assertIn(bot.PAYMENT_DETAILS_PREFIX + key,
                          [b.get("callback_data") for row in customer_payment_callbacks for b in row])
        with bot.db() as connection:
            checkout.queue_topup(connection, 3, 12, 750)
        checkout.send_topup_alert(bot, 3)
        notice = self.telegram.call_args.kwargs
        self.assertIn("تمت إضافة الرصيد إلى حسابك بنجاح.", notice["text"])
        self.assertIn("$7.50", notice["text"])
        self.assertIn("إكمال شراء الطلب", notice["reply_markup"]["inline_keyboard"][1][0]["text"])
        self.click(notice["reply_markup"]["inline_keyboard"][0][0]["callback_data"])
        self.assertIn("$5.99", self.telegram.call_args.kwargs["text"])
        self.assertIn("$7.50", self.telegram.call_args.kwargs["text"])
        self.api.assert_called_with(checkout.ENDPOINT, {"operation": "inspect", "telegram_id": "12", "product_id": "gpt"})

    def test_missing_balance_detected_again_at_confirmation(self):
        self.api.return_value = (409, {**self.quote, "error": "insufficient_balance",
                                       "balance_cents": 100, "missing_cents": 449})
        self.click(checkout.PREFIX + "confirm:" + self.oid)
        self.assertIn("$4.49", self.telegram.call_args.kwargs["text"])
        self.assertEqual(self.telegram.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                         bot.EXTERNAL_PAYMENT_MENU)

    def test_price_change_requests_a_new_confirmation(self):
        new = "5126d142-9637-4ea3-9327-935b312e1d4b"
        self.api.side_effect = [(409, {"error": "price_changed", "product_id": self.pid}),
                                (200, self.catalog), (200, {**self.quote, "id": new, "price_cents": 599})]
        self.click(checkout.PREFIX + "confirm:" + self.oid)
        info = self.telegram.call_args.kwargs
        self.assertIn("تغيّر السعر", info["text"])
        self.assertIn("$5.99", info["text"])
        self.assertEqual(info["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                         checkout.PREFIX + "confirm:" + new)

    def test_double_click_and_timeout_retry_edit_only_original_message(self):
        order = {"id": self.oid, "product_id": self.pid, "telegram_id": "12", "status": "paid",
                 "delivery": "private delivery", "message_id": 24}
        self.api.side_effect = [(200, order), (200, order), (200, {"ok": True})]

        def telegram(method, **_):
            if method == "editMessageText":
                failures = [bot.TelegramError(0), bot.TelegramError(400, not_modified=True)]
                calls = sum(call.args[0] == method for call in self.telegram.call_args_list)
                raise failures[calls - 1]

        self.telegram.side_effect = telegram
        self.click(checkout.PREFIX + "confirm:" + self.oid)
        self.click(checkout.PREFIX + "confirm:" + self.oid, message_id=27)
        edits = [call.kwargs for call in self.telegram.call_args_list if call.args[0] == "editMessageText"]
        self.assertEqual(len(edits), 2)
        self.assertEqual(edits[0], edits[1])
        self.assertEqual(edits[0]["message_id"], 24)
        self.assertIn(self.oid, edits[0]["text"])
        self.assertFalse(any("private delivery" in call.kwargs.get("text", "")
                             for call in self.telegram.call_args_list if call.args[0] == "sendMessage"))
        self.api.assert_called_with(checkout.ENDPOINT, {"operation": "delivered", "telegram_id": "12", "id": self.oid})

    def test_group_and_other_chat_cannot_confirm(self):
        self.click(checkout.PREFIX + "confirm:" + self.oid, chat_type="group")
        self.click(checkout.PREFIX + "confirm:" + self.oid, chat_id=13)
        self.api.assert_not_called()
