import hmac
import json
import sqlite3
import tempfile
import time
import urllib.parse
import unittest
from pathlib import Path
from unittest.mock import patch

import notification_bot as n


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.patches = [
            patch.object(n, "DATA", self.root),
            patch.object(n, "DATABASE", self.root / "notifications.sqlite3"),
            patch.object(n, "STORE_URL", "https://store.example"),
            patch.dict(n.os.environ, {"STORE_STATE_PATH": str(self.root / "storefront.sqlite3"),
                                      "BOT_TOKEN": "", "STOCK_NOTIFICATIONS_SECRET": ""}),
        ]
        for item in self.patches:
            item.start()
        (self.root / "users.json").write_text(json.dumps([11, 12]))
        (self.root / "languages.json").write_text(json.dumps({"11": "en", "12": "ar"}))
        with sqlite3.connect(self.root / "storefront.sqlite3") as db:
            db.execute("CREATE TABLE advertising_preferences(cid INTEGER,enabled INTEGER)")
            db.execute("INSERT INTO advertising_preferences VALUES(12,0)")
        n.setup()
        self.event = {
            "id": "stock-event-1", "product_id": "gpt", "name": ["بلس", "Plus"],
            "added": 3, "stock": 5, "price_cents": 395,
        }

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_legacy_opt_out_is_respected_and_event_is_idempotent(self):
        self.assertEqual(n.preference(11), ("en", True))
        self.assertEqual(n.preference(12), ("ar", False))
        n.queue_event(self.event)
        n.queue_event(self.event)
        with n.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)
            self.assertEqual([row[0] for row in db.execute("SELECT cid FROM deliveries")], [11])
        with patch.object(n, "telegram") as send:
            self.assertTrue(n.deliver_one())
            send.assert_called_once()
            self.assertIn("$3.95", send.call_args.kwargs["text"])
            self.assertEqual(send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"],
                             "https://store.example/?product=gpt")
            self.assertFalse(n.deliver_one())

    def test_stop_after_queue_suppresses_pending_delivery(self):
        n.queue_event(self.event)
        n.subscribe(11, False)
        with patch.object(n, "telegram") as send:
            n.deliver_one()
            send.assert_not_called()

    def test_failed_delivery_retries_and_conflicting_id_rejected(self):
        n.queue_event(self.event)
        with patch.object(n, "telegram", side_effect=n.TelegramError(429, retry_after=30)):
            n.deliver_one()
        with n.db() as db:
            self.assertEqual(db.execute("SELECT status FROM deliveries").fetchone()[0], "pending")
        with self.assertRaises(ValueError):
            n.queue_event({**self.event, "stock": 10})

    def test_html_escaped_and_invalid_stock_rejected(self):
        card = n.notification({**self.event, "name": ["<test>", "<test>"]}, "ar")
        self.assertIn("&lt;test&gt;", card["text"])
        with self.assertRaises(ValueError):
            n.validate_event({**self.event, "stock": 1})

    def test_statistics_use_existing_subscribers_and_are_private(self):
        n.subscribe(43, True)
        n.subscribe(n.ADMIN_ID, True)
        n.queue_event(self.event)
        with patch.object(n, "telegram"):
            n.deliver_one()
        callback = {"id": "stats", "data": "admin:statistics", "from": {"id": 43},
            "message": {"chat": {"id": 43, "type": "private"}}}
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": callback})
            self.assertEqual(send.call_args.args[0], "answerCallbackQuery")
            n.process_update({"callback_query": {**callback,"from":{"id": n.ADMIN_ID},
                "message":{"chat":{"id":n.ADMIN_ID,"type":"private"}}}})
            text = send.call_args.kwargs["text"]
            self.assertIn("حسابات العملاء المعروفة: 3",text)
            self.assertIn("مفعّلو الإشعارات: 2",text)
            self.assertIn("موقفو الإشعارات: 1",text)
            self.assertIn("الإشعارات المرسلة للعملاء: 1",text)

    def test_statistics_query_failure_does_not_stop_start_commands(self):
        import contextlib
        @contextlib.contextmanager
        def failed_query():
            raise sqlite3.OperationalError("simulated old database issue")
            yield
        with patch.object(n,"db",failed_query), patch.object(n,"telegram") as send:
            n.statistics_panel(n.ADMIN_ID)
            self.assertIn("تعذر تحميل",send.call_args.kwargs["text"])
        with patch.object(n,"telegram") as send:
            n.process_update({"message":{"chat":{"id":n.ADMIN_ID,"type":"private"},
                "from":{"id":n.ADMIN_ID},"text":"/start"}})
            self.assertEqual(send.call_args.args[0],"sendMessage")

    def test_admin_button_launches_telegram_for_owner_and_allowed_partner(self):
        with patch.dict(n.os.environ, {"TELEGRAM_CO_ADMIN_USER_IDS": "11,not-a-user"}):
            for cid in (n.ADMIN_ID, 11):
                self.assertEqual(n.keyboard(cid)["inline_keyboard"][-1][0]["callback_data"], "admin")
            self.assertFalse(any(button.get("callback_data") == "admin"
                                 for row in n.keyboard(12)["inline_keyboard"] for button in row))

    def test_only_owner_can_rename_the_telegram_web_app_button(self):
        chat = {"id": n.ADMIN_ID, "type": "private"}
        call = {"id": "1", "from": {"id": n.ADMIN_ID}, "message": {"chat": chat}, "data": "manage:menu"}
        with patch.object(n, "telegram", return_value={"message_id": 55}) as send:
            n.process_update({"callback_query": call})
            n.process_update({"message": {"chat": chat, "from": {"id": n.ADMIN_ID},
                "reply_to_message": {"message_id": 55}, "text": "متجر Ai Digital"}})
            send.assert_any_call("setChatMenuButton", menu_button={"type": "web_app",
                "text": "متجر Ai Digital", "web_app": {"url": "https://store.example/"}})
            self.assertEqual(n.read_state("store-menu-label"), "متجر Ai Digital")
            self.assertIsNone(n.read_state("store-menu-prompt"))

    def test_bot_appearance_adds_channel_and_edits_a_localized_button(self):
        chat = {"id": n.ADMIN_ID, "type": "private"}
        with patch.object(n, "telegram", return_value={"message_id": 55}):
            for action, value in (("labels:channel", "جديد المتجر"), ("links:channel", "@fixture_channel")):
                n.process_update({"callback_query": {"id": "edit", "from": {"id": n.ADMIN_ID},
                    "message": {"chat": chat}, "data": "manage:" + action}})
                n.process_update({"message": {"chat": chat, "from": {"id": n.ADMIN_ID},
                    "reply_to_message": {"message_id": 55}, "text": value}})
        arabic = [item for row in n.keyboard(12)["inline_keyboard"] for item in row if "url" in item]
        english = [item for row in n.keyboard(11)["inline_keyboard"] for item in row if "url" in item]
        self.assertEqual(arabic, [{"text": "📢 جديد المتجر", "url": "https://t.me/fixture_channel", "style": "success"}])
        self.assertEqual(english[0]["text"], "📢 What's new")
        self.assertIsNone(n.telegram_link("https://t.me.invalid/example"))

    def test_outline_icons_keep_existing_button_labels_and_actions(self):
        n.write_state("appearance:labels:language", {"ar": "اختر لغتك", "en": "Choose language"})
        n.subscribe(n.ADMIN_ID, True, "en")
        before = n.keyboard(n.ADMIN_ID, custom_icons=False)["inline_keyboard"]
        after = n.keyboard(n.ADMIN_ID)["inline_keyboard"]
        self.assertEqual(len(before), len(after))
        for plain_row, styled_row in zip(before, after):
            self.assertEqual(len(plain_row), len(styled_row))
            for plain, styled in zip(plain_row, styled_row):
                self.assertEqual({k: v for k, v in plain.items() if k != "text"},
                                 {k: v for k, v in styled.items() if k not in ("text", "icon_custom_emoji_id")})
                self.assertEqual(styled["text"], plain["text"].split(" ", 1)[1]
                                 if "icon_custom_emoji_id" in styled else plain["text"])
        self.assertEqual(after[2][0]["icon_custom_emoji_id"], n.DEFAULT_BUTTON_ICONS["language"])
        with n.db() as connection:
            connection.execute("INSERT INTO bot_state VALUES ('bot-icons:language','1234')")
        self.assertEqual(n.keyboard(n.ADMIN_ID)["inline_keyboard"][2][0]["icon_custom_emoji_id"], "1234")

    def test_new_users_start_in_english_and_language_choice_survives_restart_command(self):
        cid = 12345
        start = {"chat": {"id": cid, "type": "private"},
                 "from": {"id": cid, "language_code": "ar"}, "text": "/start"}
        with patch.object(n, "telegram") as send:
            n.process_update({"message": start})
            self.assertEqual(n.preference(cid), ("en", True))
            self.assertIn("Welcome", send.call_args.kwargs["text"])
            callback = {"id": "language", "from": {"id": cid}, "data": "notifications:language"}
            n.process_update({"callback_query": callback})
            rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
            self.assertEqual([button["text"] for button in rows[0]], ["English", "العربية"])
            n.process_update({"callback_query": {**callback, "data": "notifications:language:ar"}})
            n.process_update({"message": start})
            self.assertEqual(n.preference(cid), ("ar", True))
            self.assertIn("يا هلا", send.call_args.kwargs["text"])

    def test_arabic_label_uses_existing_translator_and_keeps_previous_pair_on_failure(self):
        arabic = "حسابات مختارة لكم"
        key = "appearance:labels:store"
        n.write_state("appearance:labels:ar:store", "الاسم القديم")
        n.write_state("appearance:labels:en:store", "Old store name")
        self.assertEqual(n.current_label("store", "en"), "Old store name")
        with patch("chatgpt_extension.translate_text", return_value="Curated accounts") as translate:
            confirmation = n.save_button_labels(key, arabic)
            translate.assert_called_once_with(arabic, "en", timeout=8)
        self.assertIn("Curated accounts", confirmation)
        self.assertEqual(n.current_label("store", "ar"), arabic)
        self.assertEqual(n.current_label("store", "en"), "Curated accounts")
        with patch("chatgpt_extension.translate_text", return_value="لم تنجح الترجمة"):
            self.assertIsNone(n.save_button_labels(key, "نسخة أخرى للاختبار"))
        self.assertEqual(n.current_label("store", "en"), "Curated accounts")
        n.save_button_labels(key, "/reset")
        self.assertEqual(n.current_label("store", "en"), n.BUTTON_LABELS["store"][2])
        self.assertEqual(n.current_label("store", "ar"), n.BUTTON_LABELS["store"][1])

    def test_owner_can_rename_store_from_a_plain_message_with_a_mixed_language_label(self):
        cid = n.ADMIN_ID
        chat = {"id": cid, "type": "private"}
        update = {"id": "edit", "from": {"id": cid}, "message": {"chat": chat}, "data": "manage:labels:store"}
        with patch.object(n, "telegram", return_value={"message_id": 55}) as send, \
             patch("chatgpt_extension.translate_text") as translate:
            n.process_update({"callback_query": update})
            n.process_update({"message": {"chat": chat, "from": {"id": cid}, "text": "موقع Ai Digital الرسمي"}})
            translate.return_value = "Open Ai Digital Website"
            n.process_update({"message": {"chat": chat, "from": {"id": cid}, "text": "افتح موقع Ai Digital"}})
            self.assertEqual(n.current_label("store", "ar"), "افتح موقع Ai Digital")
            self.assertEqual(n.current_label("store", "en"), "Open Ai Digital Website")
            self.assertEqual(translate.call_count, 1)
            self.assertEqual(send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"],
                             "https://store.example/")
        self.assertIsNone(n.read_state("appearance-prompt"))
        self.assertEqual(n.english_button_label("موقع Ai Digital"), "Ai Digital Website")

    def test_only_owner_can_edit_welcome_and_photo_is_sent_before_the_message(self):
        for cid in (11, n.ADMIN_ID):
            chat = {"id": cid, "type": "private"}
            with patch.dict(n.os.environ, {"TELEGRAM_CO_ADMIN_USER_IDS": "11"}), \
                 patch.object(n, "telegram", return_value={"message_id": 55}):
                for action, content in (("welcome:ar", {"text": "أهلًا بك في Ai Digital"}),
                                        ("photo", {"photo": [{"file_id": "fixture-photo"}]})):
                    n.process_update({"callback_query": {"id": "edit", "from": {"id": cid},
                        "message": {"chat": chat}, "data": "manage:" + action}})
                    n.process_update({"message": {"chat": chat, "from": {"id": cid},
                        "reply_to_message": {"message_id": 55}, **content}})
            self.assertEqual(n.read_state("appearance:photo"), "fixture-photo" if cid == n.ADMIN_ID else None)
        with patch.object(n, "telegram") as send:
            n.welcome(12)
            self.assertEqual([call.args[0] for call in send.call_args_list], ["sendPhoto", "sendMessage"])
            self.assertEqual(send.call_args_list[0].kwargs["photo"], "fixture-photo")
            self.assertIn("أهلًا بك في Ai Digital", send.call_args.kwargs["text"])
        with patch.object(n, "telegram") as send:
            n.welcome(12, include_photo=False)
            send.assert_called_once()

    def test_animated_channel_icon_is_preserved_and_has_a_plain_fallback(self):
        n.write_state("appearance:links:channel", "https://t.me/fixture_channel")
        with n.db() as connection:
            connection.execute("INSERT INTO bot_state VALUES ('bot-icons:channel','1234')")
        first = [item for row in n.keyboard(12)["inline_keyboard"] for item in row if "url" in item]
        self.assertEqual(first[0]["icon_custom_emoji_id"], "1234")
        self.assertEqual(first[0]["text"], "قناة المتجر"); self.assertEqual(first[0], {"text": "قناة المتجر", "icon_custom_emoji_id": "1234", "url": "https://t.me/fixture_channel", "style": "success"})
        with patch.object(n, "telegram", side_effect=[None, n.TelegramError(400), None]) as send:
            n.welcome(12)
            rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
            self.assertIn([{"text": "📢 قناة المتجر", "url": "https://t.me/fixture_channel", "style": "success"}], rows)

    def test_stock_outbox_retry_does_not_create_a_second_delivery(self):
        result = (200, {"events": [self.event]})
        with patch.object(n, "store_request", side_effect=[result, (503, {}), result, (200, {"ok": True})]):
            n.pull_stock_announcements()
            n.pull_stock_announcements()
        with n.db() as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM deliveries").fetchone()[0], 1)

    def test_mini_admin_requires_fresh_signed_telegram_data_and_admin_id(self):
        def signed_query(cid, timestamp):
            data = {"user": json.dumps({"id": cid}), "auth_date": str(timestamp), "query_id": "test-query"}
            check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
            secret = hmac.digest(b"WebAppData", b"fake-bot-token", "sha256")
            return urllib.parse.urlencode({**data, "hash": hmac.digest(secret, check.encode(), "sha256").hex()})

        now = int(time.time())
        with patch.dict(n.os.environ, {"BOT_TOKEN": "fake-bot-token", "TELEGRAM_CO_ADMIN_USER_IDS": "11"}):
            owner = signed_query(n.ADMIN_ID, now)
            self.assertTrue(n.verified_mini_admin(owner))
            self.assertTrue(n.verified_mini_admin(signed_query(11, now)))
            self.assertFalse(n.verified_mini_admin(signed_query(12, now)))
            self.assertFalse(n.verified_mini_admin(signed_query(n.ADMIN_ID, now - 3601)))
            self.assertFalse(n.verified_mini_admin(owner + "&user=invalid"))
            self.assertFalse(n.verified_mini_admin(owner.replace("test-query", "altered-query")))

    def test_admin_launch_identifies_the_bot_and_the_authorized_account(self):
        secret = "fixture-secret-for-launch-check"
        with patch.dict(n.os.environ, {"BOT_TOKEN": "333:fake-token", "STOCK_NOTIFICATIONS_SECRET": secret}), \
             patch.object(n.time, "time", return_value=1700000000), patch.object(n, "telegram") as send:
            n.open_mini_admin(n.ADMIN_ID)
            url = send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
            grant = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["tg_admin"][0]
            payload = f"333.{n.ADMIN_ID}.1700000000"
            signature = hmac.digest(secret.encode(), f"telegram-admin-launch:v1:{payload}".encode(), "sha256").hex()
            self.assertEqual(grant, f"{payload}.{signature}")
            self.assertNotIn("fake-token", url)

    def test_admin_entry_handles_private_commands_and_site_deep_link(self):
        with patch.object(n, "telegram") as send:
            for command in ("/admin", "/start admin"):
                owner = {"chat": {"id": n.ADMIN_ID, "type": "private"}, "from": {"id": n.ADMIN_ID}, "text": command}
                n.process_update({"message": owner})
                button = send.call_args.kwargs["reply_markup"]["inline_keyboard"][1][0]
                self.assertEqual(button["web_app"]["url"], "https://store.example/admin")
            visitor = {"chat": {"id": 42, "type": "private"}, "from": {"id": 42}, "text": "/admin"}
            n.process_update({"message": visitor})
            self.assertNotIn("reply_markup", send.call_args.kwargs)
            self.assertIn("42", send.call_args.kwargs["text"])
            n.process_update({"message": {**visitor, "text": "/myid"}})
            self.assertEqual(send.call_args.kwargs["text"], "Telegram ID: 42")
            send.reset_mock()
            n.process_update({"message": {**visitor, "from": {"id": 99}, "text": "/myid"}})
            send.assert_not_called()

    def test_website_topup_config_only_exports_receive_details_and_bot_identifier(self):
        with patch.dict(n.os.environ, {"BOT_TOKEN": "123:fake-token", "PAYMENT_USDT_TRC20": "fake-wallet",
                                       "PAYMENT_BANK_ACCOUNT": "not-published", "BINANCE_API_SECRET": "not-published"},
                        clear=True):
            self.assertEqual(n.website_topup_config(), {
                "bot_id": "123", "methods": [{"id": "trc20", "address": "fake-wallet"}],
                "admin_ids": [str(n.ADMIN_ID)],
            })

    def test_website_topup_alert_opens_the_admin_receipt_and_retries_ack_without_resending(self):
        receipt = "9fdbf436-b6a4-4432-8ea2-f2aa21c82d61"
        alerts = {"topups": [{"id": receipt, "name": "USDT · TRC-20", "telegram_id": "12"}]}
        with patch.object(n, "website_topup_request", side_effect=[alerts, OSError(), alerts, {"ok": True}]), \
             patch.object(n, "telegram") as send, \
             patch.dict(n.os.environ, {"BOT_TOKEN": "123:fake-token", "STOCK_NOTIFICATIONS_SECRET": "fixture-secret-over-24-bytes"}):
            with self.assertRaises(OSError):
                n.send_website_topup_alerts()
            n.send_website_topup_alerts()
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["chat_id"], n.ADMIN_ID)
        url = send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual(query["review"], [receipt])
        self.assertTrue(query["tg_admin"][0].startswith(f"123.{n.ADMIN_ID}."))

    def test_old_checkout_callback_redirects_to_store(self):
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": {"id": "callback", "from": {"id": 11}, "data": "buy:gpt"}})
        self.assertEqual(send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"],
                         "https://store.example/")


if __name__ == "__main__":
    unittest.main()
