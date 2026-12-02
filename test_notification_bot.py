import json
from email.parser import BytesParser
from email.policy import default
from io import BytesIO
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import notification_bot as n

store_request = n.store_request


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.catalog = {"categories": [{"id": "gpt"}, {"id": "canva"}], "products": {
            pid: {"category": "gpt" if product.category == "chatgpt" else product.category,
                  "name": [product.title, product.title], "desc": ["وصف المنتج", "Product description"],
                  "price": float(product.price[1:]), "stock": product.stock, "checkout_stock": product.stock}
            for key, pid in n.OWNER_PRODUCT_IDS.items() for product in [n.OWNER_PRODUCTS[key]]
        }}
        self.patches = [
            patch.object(n, "store_request", side_effect=self.mock_store_request),
            patch.object(n, "DATA", self.root),
            patch.object(n, "DATABASE", self.root / "notifications.sqlite3"),
            patch.object(n, "STORE_URL", "https://store.example"),
            patch.dict(n.os.environ, {"STORE_STATE_PATH": str(self.root / "storefront.sqlite3")}),
        ]
        for item in self.patches:
            item.start()
        (self.root / "users.json").write_text(json.dumps([11, 12]))
        (self.root / "languages.json").write_text(json.dumps({"11": "en"}))
        with sqlite3.connect(self.root / "storefront.sqlite3") as db:
            db.execute("CREATE TABLE advertising_preferences(cid INTEGER,enabled INTEGER)")
            db.execute("INSERT INTO advertising_preferences VALUES(12,0)")
        n.setup()
        self.event = {
            "id": "stock-event-1", "product_id": "gpt", "name": ["بلس", "Plus"],
            "added": 3, "stock": 5, "price_cents": 395,
        }

    def mock_store_request(self, path, body=None):
        if path == "/api/catalog":
            return 200, self.catalog
        if path == "/internal/inventory" and body["operation"] == "set_stock":
            self.catalog["products"][body["product_id"]]["checkout_stock"] = body["stock"]
            return 200, {"stock": body["stock"]}
        return 503, {}

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_store_http_requests_identify_the_bot_and_preserve_internal_auth(self):
        with patch.dict(n.os.environ, {"STOCK_NOTIFICATIONS_SECRET": "test-store-secret"}), \
             patch.object(n.urllib.request, "urlopen") as open_url:
            for path, body in (("/api/catalog", None), ("/internal/catalog/products", {"id": "demo"})):
                with self.subTest(path=path):
                    response = BytesIO(b'{"ok":true}')
                    response.status = 200
                    open_url.return_value = response
                    self.assertEqual(store_request(path, body), (200, {"ok": True}))
                    request = open_url.call_args.args[0]
                    self.assertEqual(request.get_header("User-agent"), "AiDigitalBot/1.0")
                    self.assertEqual(request.get_header("Authorization"),
                                     "Bearer test-store-secret" if body is not None else None)
                    self.assertEqual(request.get_method(), "POST" if body is not None else "GET")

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

    def test_old_checkout_callback_redirects_to_store(self):
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": {"id": "callback", "from": {"id": 11}, "data": "buy:gpt"}})
        rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertIn("https://store.example/", [button["web_app"]["url"]
                                                for row in rows for button in row if "web_app" in button])

    def test_start_sends_banner_then_welcome_then_product_menu(self):
        for cid, greeting in ((98, "Welcome to Ai Digital"), (12, "أهلًا بك في Ai Digital")):
            with self.subTest(cid=cid), patch.object(n, "telegram") as send:
                n.process_update({"message": {"from": {"id": cid},
                                              "chat": {"id": cid, "type": "private"}, "text": "/start"}})
                self.assertEqual([call.args[0] for call in send.call_args_list],
                                 ["sendPhoto", "sendMessage", "sendMessage"])
                photo, welcome, menu = [call.kwargs for call in send.call_args_list]
                self.assertEqual(photo["photo"].name, "welcome_banner.png")
                self.assertTrue(photo["photo"].read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertIn(greeting, welcome["text"])
                self.assertIn("keyboard", welcome["reply_markup"])
                self.assertEqual(menu["reply_markup"], n.keyboard(cid))
                send.reset_mock()
                n.process_update({"callback_query": {"id": "back", "from": {"id": cid},
                                                     "data": "ramzoon:home"}})
                self.assertNotIn("sendPhoto", [call.args[0] for call in send.call_args_list])

    def test_local_banner_is_uploaded_as_multipart_and_existing_photos_use_json(self):
        photo = Path(n.__file__).with_name("welcome_banner.png")
        with patch.dict(n.os.environ, {"BOT_TOKEN": "test-token"}), patch.object(
                n.urllib.request, "urlopen", return_value=BytesIO(b'{"ok":true,"result":{"message_id":7}}')) as request:
            self.assertEqual(n.telegram("sendPhoto", chat_id=11, photo=photo), {"message_id": 7})
        sent = request.call_args.args[0]
        self.assertTrue(sent.full_url.endswith("/sendPhoto"))
        message = BytesParser(policy=default).parsebytes(
            ("Content-Type: " + sent.get_header("Content-type") + "\r\n\r\n").encode() + sent.data)
        parts = {part.get_param("name", header="content-disposition"): part for part in message.iter_parts()}
        self.assertEqual(parts["chat_id"].get_payload(decode=True), b"11")
        self.assertEqual(parts["photo"].get_filename(), "welcome_banner.png")
        self.assertEqual(parts["photo"].get_content_type(), "image/png")
        self.assertEqual(parts["photo"].get_payload(decode=True), photo.read_bytes())
        with patch.dict(n.os.environ, {"BOT_TOKEN": "test-token"}), patch.object(
                n.urllib.request, "urlopen", return_value=BytesIO(b'{"ok":true,"result":{}}')) as request:
            n.telegram("sendPhoto", chat_id=11, photo="existing-file-id")
        sent = request.call_args.args[0]
        self.assertEqual(sent.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(sent.data)["photo"], "existing-file-id")

    def test_external_payment_methods_use_detail_callbacks_and_owner_icons(self):
        self.assertTrue(any(item.get("callback_data") == n.EXTERNAL_PAYMENT_MENU
                            for row in n.keyboard(11)["inline_keyboard"] for item in row))
        with n.db() as db:
            db.execute("INSERT INTO bot_state VALUES (?,?)", (n.BOT_ICON_PREFIX + "pay-binance", "123"))
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": {"id": "payments", "from": {"id": 11},
                                                 "data": n.EXTERNAL_PAYMENT_MENU}})
        rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual([row[0]["callback_data"] for row in rows[:-3]],
                         [n.PAYMENT_DETAILS_PREFIX + key for key in
                          ("pay-binance", "pay-bybit", "pay-bep", "pay-tron", "pay-ton")])
        self.assertEqual(rows[-2][0]["callback_data"], n.RECEIPT_MENU)
        self.assertEqual(rows[0][0]["icon_custom_emoji_id"], "123")
        self.assertFalse(any("web_app" in row[0] for row in rows))
        self.assertEqual(rows[-1][0]["callback_data"], "ramzoon:home")
        self.assertEqual(n.icon_labels("en")["pay-binance"], "Binance Pay")

    def test_supplied_icons_only_augment_button_fields_in_both_languages(self):
        def menus(language, enabled):
            n.subscribe(n.ADMIN_ID, enabled, language)
            rows = n.keyboard(n.ADMIN_ID)["inline_keyboard"]
            rows += n.catalog_product_rows(language, "canva", self.catalog)
            with patch.object(n, "send_menu") as send:
                n.external_payments_menu(n.ADMIN_ID, language)
            return rows + send.call_args.args[2]

        for language in ("en", "ar"):
            for enabled in (False, True):
                with self.subTest(language=language, enabled=enabled):
                    with patch.object(n, "DEFAULT_BUTTON_ICONS", {}):
                        original = menus(language, enabled)
                    decorated = menus(language, enabled)
                    strip_icons = lambda rows: [[{k: v for k, v in item.items()
                                                  if k != "icon_custom_emoji_id"}
                                                 for item in row] for row in rows]
                    self.assertEqual(strip_icons(decorated), strip_icons(original))
                    found = {item.get("icon_custom_emoji_id") for row in decorated for item in row}
                    expected = set(n.DEFAULT_BUTTON_ICONS.values()) - {
                        n.DEFAULT_BUTTON_ICONS["enable" if enabled else "disable"]}
                    self.assertTrue(expected.issubset(found))

    def test_icon_upgrade_preserves_label_presence_and_later_owner_edits(self):
        marker = "button-icons:2026-12-01"
        with n.db() as db:
            db.execute("DELETE FROM bot_state WHERE key=?", (marker,))
            db.execute("INSERT INTO bot_state VALUES (?,?)", (n.BOT_ICON_PREFIX + "pay-binance", "old"))
        n.setup()
        self.assertEqual(n.bot_icons()["pay-binance"], "5224584208118217907")
        self.assertNotIn("language", n.bot_icons())
        with n.db() as db:
            db.execute("UPDATE bot_state SET value='123' WHERE key=?", (n.BOT_ICON_PREFIX + "pay-binance",))
        n.setup()
        self.assertEqual(n.bot_icons()["pay-binance"], "123")

    def test_selecting_payment_shows_exact_copy_text_and_accepts_receipt_without_second_step(self):
        method = "pay-bep"
        payment_address = "0x" + "01" * 20
        callback = {
            "id": "payment", "from": {"id": 11}, "data": n.PAYMENT_DETAILS_PREFIX + method,
            "message": {"chat": {"id": 11, "type": "private"}},
        }
        with patch.object(n, "telegram") as send, patch.dict(n.os.environ, {"PAYMENT_USDT_BEP20": payment_address}):
            n.process_update({"callback_query": callback})
            card = send.call_args.kwargs
            self.assertEqual(card["parse_mode"], "HTML")
            self.assertIn(f"<pre>{payment_address}</pre>", card["text"])
            self.assertEqual(card["reply_markup"]["inline_keyboard"][0][0]["copy_text"], {"text": payment_address})
            self.assertTrue(n.handle_external_receipt(11, {
                "message_id": 33, "from": {"id": 11}, "photo": [{"file_id": "transfer"}],
            }))
        with n.db() as db:
            receipt = db.execute("SELECT method FROM external_receipts WHERE cid=11").fetchone()
            self.assertEqual(receipt["method"], method)

    def test_topup_queue_counts_only_uncredited_requests_and_is_owner_only(self):
        with n.db() as db:
            for i in range(1, 13):
                db.execute("INSERT INTO external_receipts(cid,message_id,method,photo_id,received_at) VALUES(11,?,'pay-tron','photo',0)", (i,))
            db.execute("INSERT INTO receipt_wallet_credits(receipt_id,cents,phase) VALUES(12,300,'credited')")
        callback = {"id": "topups", "from": {"id": 11}, "data": "owner:topups",
                    "message": {"chat": {"id": 11, "type": "private"}}}
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": callback})
            self.assertEqual(send.call_args.args[0], "answerCallbackQuery")
            callback["from"]["id"] = n.ADMIN_ID
            callback["message"]["chat"]["id"] = n.ADMIN_ID
            n.process_update({"callback_query": callback})
            card = send.call_args.kwargs
            self.assertIn("11", card["text"])
            rows = card["reply_markup"]["inline_keyboard"]
            self.assertEqual(rows[0][0]["callback_data"], "owner:receipts:11")
            self.assertEqual(rows[10][0]["callback_data"], "owner:topups:2")
        self.assertIn("(11)", n.topup_requests_button()["text"])

    def test_external_receipt_is_saved_once_and_alerts_only_the_owner(self):
        identity = {"id": 12, "language_code": "ar"}
        chat = {"id": 12, "type": "private"}
        with patch.object(n, "telegram") as send:
            n.process_update({"message": {"message_id": 40, "from": identity, "chat": chat,
                                          "text": "/start receipt-pay-binance"}})
            self.assertEqual(send.call_args.kwargs["reply_markup"], {"force_reply": True})
            n.process_update({"message": {"message_id": 41, "from": identity, "chat": chat, "text": "تم"}})
            self.assertIn("صورة التحويل فقط", send.call_args.kwargs["text"])
            photo = {"message_id": 42, "from": identity, "chat": chat,
                     "photo": [{"file_id": "small"}, {"file_id": "large"}]}
            for _ in range(2):
                n.process_update({"message": photo})
                self.assertIn("بانتظار مراجعة الإدارة", send.call_args.kwargs["text"])
            self.assertTrue(n.deliver_receipt_alert())
            self.assertEqual(send.call_args.args[0], "sendPhoto")
            self.assertEqual(send.call_args.kwargs["chat_id"], n.ADMIN_ID)
            self.assertEqual(send.call_args.kwargs["photo"], "large")
            self.assertTrue(send.call_args.kwargs["protect_content"])
            self.assertFalse(n.deliver_receipt_alert())
        with n.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM external_receipts").fetchone()[0], 1)

    def test_receipt_review_requires_owner_and_transient_alerts_retry(self):
        with patch.object(n, "telegram"):
            n.prompt_receipt(12, "ar", "pay-ton")
            self.assertTrue(n.handle_external_receipt(12, {"message_id": 9, "from": {"id": 12},
                                                          "photo": [{"file_id": "receipt"}]}))
        with patch.object(n, "telegram", side_effect=n.TelegramError(429, retry_after=75)):
            self.assertTrue(n.deliver_receipt_alert())
            self.assertFalse(n.deliver_receipt_alert())
        callback = {"id": "view", "from": {"id": 12}, "data": "owner:receipts:1",
                    "message": {"chat": {"id": 12, "type": "private"}}}
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": callback})
            self.assertEqual(send.call_args.args[0], "answerCallbackQuery")
            callback["from"]["id"] = n.ADMIN_ID
            callback["message"]["chat"]["id"] = n.ADMIN_ID
            n.process_update({"callback_query": callback})
            self.assertEqual(send.call_args.args[0], "sendPhoto")
            self.assertEqual(send.call_args.kwargs["photo"], "receipt")

    def test_rejected_receipt_leaves_queue_and_cannot_credit(self):
        with patch.object(n, "telegram") as send, patch.object(n, "store_request") as wallet:
            n.prompt_receipt(11, "en", "pay-bep")
            n.handle_external_receipt(11, {"message_id": 19, "from": {"id": 11},
                                          "photo": [{"file_id": "receipt"}]})
            n.owner_catalog_action(n.ADMIN_ID, "owner:receipt-reject:1")
            self.assertIn("تم رفض الإيصال", send.call_args.kwargs["caption"])
            self.assertIn("(0)", n.topup_requests_button()["text"])
            n.owner_catalog_action(n.ADMIN_ID, "owner:receipt-approve:1")
            n.owner_catalog_action(n.ADMIN_ID, "owner:credit:1")
            self.assertIn("تم رفض الإيصال", send.call_args.kwargs["caption"])
            wallet.assert_not_called()

    def test_owner_credits_the_receipt_customer_once_after_confirmation(self):
        owner = {"id": n.ADMIN_ID}
        owner_chat = {"type": "private", "id": n.ADMIN_ID}
        customer = {"id": 12}
        with patch.object(n, "BOT_USERNAME", "SAU2030_bot"), patch.object(n, "telegram") as send, patch.object(n, "store_request") as api:
            n.prompt_receipt(12, "ar", "pay-binance")
            n.handle_external_receipt(12, {"message_id": 9, "from": customer, "photo": [{"file_id": "receipt"}]})
            self.assertTrue(n.deliver_receipt_alert())
            self.assertEqual(send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "owner:receipt-approve:1")
            def click(value):
                n.process_update({"callback_query": {"id": "credit", "from": owner, "data": value,
                                                     "message": {"chat": owner_chat}}})
            click("owner:receipt-approve:1")
            api.assert_not_called()
            send.return_value = {"message_id": 80}
            click("owner:credit:1")
            n.process_update({"message": {"message_id": 81, "from": owner, "chat": owner_chat, "text": "٦٫٥٠",
                                          "reply_to_message": {"message_id": 80, "from": {"is_bot": True, "username": "SAU2030_bot"}}}})
            confirmation = send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
            self.assertEqual(confirmation, "owner:credit-confirm:1:650")
            api.assert_not_called()
            api.return_value = 200, {"receipt_id": "1", "cents": 650, "balance_cents": 850}
            click(confirmation)
            self.assertIn("$8.50", send.call_args.kwargs["text"])
            click(confirmation)
            api.assert_called_once_with("/internal/wallet/credit", {"receipt_id": "1", "telegram_id": "12", "cents": 650})

    def test_unconfirmed_or_non_owner_credit_cant_call_the_wallet(self):
        with patch.object(n, "telegram") as send, patch.object(n, "store_request") as api:
            n.prompt_receipt(12, "ar", "pay-tron")
            n.handle_external_receipt(12, {"message_id": 9, "from": {"id": 12}, "photo": [{"file_id": "receipt"}]})
            for cid in (12, n.ADMIN_ID):
                n.process_update({"callback_query": {"id": "credit", "from": {"id": cid}, "data": "owner:credit-confirm:1:650",
                                                     "message": {"chat": {"id": cid, "type": "private"}}}})
            api.assert_not_called()

    def test_private_admin_notes_are_shared_and_can_change_status(self):
        owner, partner = n.ADMIN_ID, 12
        with patch.dict(n.os.environ, {"TELEGRAM_CO_ADMIN_USER_IDS": str(partner)}), patch.object(
            n, "BOT_USERNAME", "SAU2030_bot"
        ), patch.object(n, "telegram", return_value={"message_id": 80}) as send:
            def click(cid, data):
                n.process_update({"callback_query": {"id": "notes", "from": {"id": cid}, "data": data,
                                                     "message": {"chat": {"type": "private", "id": cid}}}})
            click(owner, "owner:notes:add:purchased")
            reply={"message": {"message_id": 81, "from": {"id": owner},
                              "chat": {"type": "private", "id": owner}, "text": "حساب لعبة\nتفاصيل <تجريبية>",
                              "reply_to_message": {"message_id": 80, "from": {"is_bot": True, "username": "SAU2030_bot"}}}}
            n.process_update(reply)
            self.assertIn("&lt;تجريبية&gt;", send.call_args.kwargs["text"])
            n.process_update(reply)
            click(partner, "owner:notes:list:purchased")
            rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
            self.assertTrue(any("حساب لعبة" in item["text"] for row in rows for item in row))
            click(partner, "owner:notes:set:1:sold")
            self.assertIn("تم البيع", send.call_args.kwargs["text"])
            click(11, "owner:notes:view:1")
            self.assertEqual(send.call_args.args[0], "answerCallbackQuery")
        with n.db() as connection:
            notes = connection.execute("SELECT title,status FROM admin_notes").fetchall()
        self.assertEqual([tuple(note) for note in notes], [("حساب لعبة", "sold")])

    def test_activity_records_valid_customer_actions_once_without_message_contents(self):
        customer = {"id": 21, "username": "sample_customer"}
        chat = {"id": 21, "type": "private"}
        with patch.object(n, "telegram") as send:
            start = {"message": {"from": customer, "chat": chat, "message_id": 10,
                                  "date": 1796076000, "text": "/start topup"}}
            n.process_update(start)
            for update_id, data in ((20, n.CHATGPT_CATEGORY), (21, n.PAYMENT_DETAILS_PREFIX + "pay-tron")):
                update={"update_id": update_id,"callback_query": {"id": str(update_id), "from": customer,
                        "message": {"chat": chat}, "data": data}}
                n.process_update(update)
                n.process_update(update)
            n.process_update({"message": {"from": customer, "chat": chat, "message_id": 11,
                                          "text": "PRIVATE MESSAGE BODY"}})
            n.process_update({"message": {"from": customer, "chat": chat, "message_id": 12,
                                          "photo": [{"file_id": "PRIVATE PHOTO"}]}})
            with n.db() as db:
                feed = db.execute("SELECT username,action,detail,occurred_at FROM customer_activity ORDER BY id").fetchall()
            self.assertEqual([r["action"] for r in feed],
                             ["أرسل /start", "فتح قسم", "فتح بيانات طريقة الشحن", "أرسل إيصال تحويل"])
            self.assertEqual(feed[0]["occurred_at"], 1796076000)
            self.assertEqual(feed[0]["username"], "sample_customer")
            self.assertEqual(feed[-1]["detail"], "USDT · TRC-20")
            n.process_update({"callback_query": {"id": "view", "from": customer,
                             "message": {"chat": chat}, "data": "owner:activity"}})
            self.assertEqual(send.call_args.args[0], "answerCallbackQuery")
            admin_chat = {"id": n.ADMIN_ID, "type": "private"}
            n.process_update({"callback_query": {"id": "view", "from": {"id": n.ADMIN_ID},
                             "message": {"chat": admin_chat}, "data": "owner:activity:21"}})
            self.assertIn("@sample_customer", send.call_args.kwargs["text"])
            self.assertNotIn("PRIVATE", send.call_args.kwargs["text"])

    def test_owner_can_append_multiple_account_messages_then_finish_the_batch(self):
        catalog = {"categories": [{"id": "gpt", "name": "ChatGPT"}],
                   "products": {"gpt": {"category": "gpt", "name": ["ChatGPT", "ChatGPT"]}}}
        results = [(200, catalog), (200, {"name": "ChatGPT"}),
                   (200, {"added": 1, "batch_count": 1}), (200, {"added": 1, "batch_count": 2}),
                   (200, {"added": 1, "batch_count": 3}),
                   (200, {"batch_count": 3, "product_count": 3})]
        with patch.dict(n.os.environ, {"TELEGRAM_CO_ADMIN_USER_IDS": "12"}), patch.object(
            n, "store_request", side_effect=results
        ) as api, patch.object(n, "telegram") as send:
            cid = 12
            n.process_update({"callback_query": {
                "id": "pick", "from": {"id": cid},
                "data": "owner:inventory-pick:" + n.inventory_product_token("gpt"),
                "message": {"chat": {"id": cid, "type": "private"}},
            }})
            for mid, text in enumerate(("3", "code-one", "code-two", "code-three", "تم"), start=10):
                n.process_update({"message": {"chat": {"id": cid, "type": "private"},
                                             "from": {"id": cid}, "message_id": mid, "text": text}})
            self.assertEqual([call.args[1]["operation"] for call in api.call_args_list[1:]],
                             ["begin", "append", "append", "append", "finish"])
            self.assertIsNone(n.inventory_draft(cid))
            self.assertIn("3 حساب", send.call_args.kwargs["text"])

    def test_admin_command_opens_shared_panel_or_shows_only_the_callers_id(self):
        with patch.dict(n.os.environ, {"TELEGRAM_CO_ADMIN_USER_IDS": "12"}), patch.object(n, "telegram") as send:
            def command(cid, text):
                n.process_update({"message": {"chat": {"id": cid, "type": "private"}, "from": {"id": cid},
                                              "message_id": 99, "text": text}})
                return send.call_args.kwargs
            self.assertIn("لوحة تحكم", command(12, "/admin")["text"])
            self.assertIn("<code>11</code>", command(11, "/admin")["text"])
            self.assertNotIn("12", command(11, "/admin")["text"])
            self.assertIn("<code>12</code>", command(12, "/myid")["text"])

    def test_co_admin_shares_receipts_wallet_status_and_panel_access(self):
        partner = 7777
        with patch.dict(n.os.environ, {"TELEGRAM_CO_ADMIN_USER_IDS": str(partner)}), patch.object(
            n, "BOT_USERNAME", "SAU2030_bot"
        ), patch.object(n, "telegram") as send, patch.object(n, "store_request") as credit:
            def click(cid, data):
                n.process_update({"callback_query": {"id": "test", "from": {"id": cid}, "data": data,
                                                     "message": {"chat": {"type": "private", "id": cid}}}})

            click(partner, "admin")
            self.assertTrue(any(item.get("callback_data") == "owner:topups"
                                for row in send.call_args.kwargs["reply_markup"]["inline_keyboard"] for item in row))
            for cid in (11, 12):
                n.prompt_receipt(cid, "ar", "pay-ton")
                n.handle_external_receipt(cid, {"message_id": 9, "from": {"id": cid}, "photo": [{"file_id": "photo"}]})
            recipients = []
            for _ in range(4):
                self.assertTrue(n.deliver_receipt_alert())
                self.assertEqual(send.call_args.args[0], "sendPhoto")
                recipients.append(send.call_args.kwargs["chat_id"])
            self.assertCountEqual(recipients, [n.ADMIN_ID, partner, n.ADMIN_ID, partner])
            self.assertFalse(n.deliver_receipt_alert())

            click(n.ADMIN_ID, "owner:receipt-approve:1")
            click(partner, "owner:receipt-approve:2")
            send.return_value = {"message_id": 80}
            click(n.ADMIN_ID, "owner:credit:1")
            click(partner, "owner:credit:2")
            for cid, amount in ((n.ADMIN_ID, "3"), (partner, "6")):
                n.process_update({"message": {"message_id": 81, "from": {"id": cid},
                                             "chat": {"type": "private", "id": cid}, "text": amount,
                                             "reply_to_message": {"message_id": 80, "from": {"is_bot": True, "username": "SAU2030_bot"}}}})
            credit.return_value = 200, {"receipt_id": "2", "cents": 600, "balance_cents": 600}
            click(n.ADMIN_ID, "owner:credit-confirm:2:600")
            click(partner, "owner:credit-confirm:2:600")
            credit.assert_called_once_with("/internal/wallet/credit", {"receipt_id": "2", "telegram_id": "12", "cents": 600})
            self.assertIn("(1)", n.topup_requests_button()["text"])

    def test_fox_category_grid_and_owner_panel(self):
        rows = n.keyboard(11)["inline_keyboard"]
        self.assertEqual([button["text"] for button in rows[0]], ["ChatGPT", "Gemini", "Canva"])
        self.assertEqual(rows[0][0]["callback_data"], n.CHATGPT_CATEGORY)
        self.assertEqual(rows[0][0]["icon_custom_emoji_id"], "5310259124817134249")
        self.assertFalse(any(item.get("callback_data") == "admin" for row in rows for item in row))
        owner_rows = n.keyboard(n.ADMIN_ID)["inline_keyboard"]
        self.assertTrue(any(item.get("callback_data") == "admin" for row in owner_rows for item in row))

    def test_apple_pay_category_has_chat_and_mini_app_buttons(self):
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": {"id": "callback", "from": {"id": 11},
                                                 "data": n.CHATGPT_CATEGORY}})
        self.assertEqual(send.call_args.kwargs["text"], "ChatGPT")
        rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual(rows[0][0], {"text": "ChatGPT Plus · Apple Pay · $5.49",
                                     "callback_data": n.SHOW_TELEGRAM_APPLE_PAY, "style": "success"})
        self.assertEqual(rows[1][0], {"text": "GPT GO 3M (W49H) · $2.50",
                                     "callback_data": n.SHOW_CHATGPT_GO, "style": "danger"})
        self.assertEqual(rows[-1][0]["callback_data"], "ramzoon:home")
        self.assertEqual(rows[-2][0]["web_app"]["url"], "https://store.example/?category=gpt")

    def test_apple_pay_button_opens_details_and_returns_to_chatgpt(self):
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": {"id": "callback", "from": {"id": 12},
                                                 "data": n.SHOW_TELEGRAM_APPLE_PAY}})
        self.assertIn("ChatGPT Plus · Apple Pay", send.call_args.kwargs["text"])
        rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual(rows[0][0]["text"], "شراء الآن 🛒")
        self.assertTrue(rows[0][0]["callback_data"].startswith(n.balance_checkout.PREFIX))
        self.assertEqual(rows[1][-1]["callback_data"], n.CHATGPT_CATEGORY)
        self.assertEqual(rows[1][0]["web_app"]["url"], "https://store.example/?product=gpt")

    def test_chatgpt_go_shows_out_of_stock_with_only_a_back_button(self):
        with patch.object(n, "telegram") as send, patch.dict(n.os.environ, {"DISABLE_MINI_APP": "1"}):
            n.process_update({"callback_query": {"id": "callback", "from": {"id": 12},
                                                 "data": n.SHOW_CHATGPT_GO}})
        self.assertIn("$2.50 · غير متوفر 🔴", send.call_args.kwargs["text"])
        rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual(rows, [[{"text": "↩️ رجوع", "callback_data": n.CHATGPT_CATEGORY}]])

    def test_canva_products_show_prices_stock_and_category_navigation(self):
        with patch.object(n, "telegram") as send:
            n.show_category(11, "en", "canva")
            products = [row[0] for row in send.call_args.kwargs["reply_markup"]["inline_keyboard"][:3]]
            self.assertEqual([item["style"] for item in products], ["danger", "success", "success"])
            self.assertEqual([item["text"].rsplit(" · ", 1)[1] for item in products], ["$4.99", "$0.35", "$1.99"])
            for item, stock in zip(products, ("Out of stock", "Stock 19", "Stock 12")):
                n.process_update({"callback_query": {"id": "canva", "from": {"id": 11},
                                                     "data": item["callback_data"]}})
                self.assertIn(stock, send.call_args.kwargs["text"])
                rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
                self.assertEqual(rows[-1][-1]["callback_data"], n.CATEGORY_PREFIX + "canva")
                if stock != "Out of stock":
                    self.assertEqual(rows[0][0]["text"], "Buy now 🛒")

    def test_canva_stock_menu_only_lists_canva_products(self):
        with patch.object(n, "telegram") as send:
            n.owner_catalog_action(n.ADMIN_ID, "owner:category:stock:canva")
        rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual([row[0]["callback_data"] for row in rows[:-1]],
                         ["owner:edit:stock:ar:canva-admin", "owner:edit:stock:ar:canva-1y", "owner:edit:stock:ar:canva-3y"])

    def test_apple_pay_stock_indicator_is_red_when_out_of_stock(self):
        self.catalog["products"]["gpt"]["checkout_stock"] = 0
        with patch.object(n, "telegram") as send:
            n.show_telegram_apple_pay(12, "ar")
        self.assertIn("غير متوفر 🔴", send.call_args.kwargs["text"])

    def test_adding_product_works_in_private_panel_with_mini_app_disabled(self):
        owner = {"id": n.ADMIN_ID}
        chat = {"id": n.ADMIN_ID, "type": "private"}
        next_message = iter(range(100, 150))

        def telegram(method, **params):
            return {"message_id": next(next_message)}

        def store(path, body=None):
            if path == "/internal/catalog/products":
                return 200, {"id": body["id"], "category": body["category"]}
            return self.mock_store_request(path, body)

        def click(value):
            n.process_update({"callback_query": {"id": "admin", "from": owner, "data": value,
                                                  "message": {"chat": chat}}})

        with patch.dict(n.os.environ, {"DISABLE_MINI_APP": "1"}), \
             patch.object(n, "telegram", side_effect=telegram) as send, \
             patch.object(n, "store_request", side_effect=store) as request:
            click("admin")
            rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
            add = next(item for row in rows for item in row if item["text"] == "➕ إضافة منتجات")
            click(add["callback_data"])
            self.assertIn("اختر قسم", send.call_args.kwargs["text"])
            click("owner:add-product:category:gpt")
            for text in ("منتج اختبار", "٥٫٤٩", "وصف المنتج", "تخطي"):
                draft = n.telegram_product_admin.load(n, n.ADMIN_ID)
                n.process_update({"message": {"chat": chat, "from": owner, "text": text,
                    "reply_to_message": {"message_id": draft["prompt_id"], "from": {"is_bot": True}}}})
            draft = n.telegram_product_admin.load(n, n.ADMIN_ID)
            click("owner:add-product:save:" + draft["id"])
            self.assertIn("تمت إضافة المنتج", send.call_args.kwargs["text"])
            request.assert_called_with("/internal/catalog/products", {
                "id": draft["id"], "category": "gpt", "title": "منتج اختبار",
                "description": "وصف المنتج", "price_cents": 549, "image": "", "admin_id": str(n.ADMIN_ID),
            })
            self.assertIsNone(n.telegram_product_admin.load(n, n.ADMIN_ID))

    def test_owner_panel_requires_the_owner_private_chat(self):
        callback = {"id": "admin", "from": {"id": n.ADMIN_ID}, "data": "admin",
                    "message": {"chat": {"id": n.ADMIN_ID, "type": "private"}}}
        with patch.object(n, "telegram") as send:
            n.process_update({"callback_query": callback})
            rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
            self.assertEqual([item["callback_data"] for row in rows for item in row if "callback_data" in item],
                             ["owner:offers", "owner:topups", "owner:activity", "owner:notes", "owner:inventory", "owner:add-product", "owner:manage-products", "owner:sections:stock", "owner:sections:desc", "owner:sections:title",
                              n.BOT_ICON_PREFIX + "open", "owner:orders", "ramzoon:home"])
            send.reset_mock()
            n.process_update({"callback_query": {**callback, "from": {"id": 12}}})
            send.assert_called_once_with("answerCallbackQuery", callback_query_id="admin",
                                         text="هذه اللوحة للمالك فقط.")

    def test_owner_stock_edit_changes_public_product_availability(self):
        owner = {"id": n.ADMIN_ID}
        chat = {"id": n.ADMIN_ID, "type": "private"}
        callback = {"id": "stock", "from": owner, "data": "owner:edit:stock:ar:go",
                    "message": {"chat": chat}}
        with patch.object(n, "BOT_USERNAME", "SAU2030_bot"), patch.object(n, "telegram") as send:
            n.process_update({"callback_query": callback})
            prompt = send.call_args.kwargs["text"]
            self.assertEqual(send.call_args.kwargs["reply_markup"], {"force_reply": True})
            reply = {"from": {"is_bot": True, "username": "SAU2030_bot"}, "text": prompt}
            n.process_update({"message": {"from": owner, "chat": chat, "text": "٣", "reply_to_message": reply}})
            self.assertEqual(n.owner_stock("go"), 3)
            n.show_category(11, "en", "chatgpt")
            rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
            self.assertEqual(rows[1][0]["style"], "success")
            n.show_chatgpt_go(11, "en")
            self.assertIn("In stock 🟢 · Stock 3", send.call_args.kwargs["text"])

    def test_owner_edits_category_name_and_product_description(self):
        with patch.object(n, "BOT_USERNAME", "SAU2030_bot"), patch.object(n, "telegram") as send:
            for setting, item, value in (("title", "chatgpt", "AI Chat"), ("desc", "apple", "Owner description")):
                prompt = n.owner_edit_prompt(setting, "en", item)
                reply = {"from": {"is_bot": True, "username": "SAU2030_bot"}, "text": prompt}
                self.assertTrue(n.handle_owner_edit_reply(n.ADMIN_ID, {"reply_to_message": reply}, value))
            self.assertEqual(n.keyboard(11)["inline_keyboard"][0][0]["text"], "AI Chat")
            n.show_telegram_apple_pay(11, "en")
            self.assertIn("Owner description", send.call_args.kwargs["text"])

    def test_icon_panel_reads_renamed_and_new_catalog_items(self):
        with patch.object(n, "BOT_USERNAME", "SAU2030_bot"), patch.object(n, "telegram") as send:
            for setting, item, name in (("title", "chatgpt", "ChatGPT Renamed"),
                                        ("product-title", "go", "GPT Go Renamed")):
                prompt = n.owner_edit_prompt(setting, "en", item)
                reply = {"from": {"is_bot": True, "username": "SAU2030_bot"}, "text": prompt}
                self.assertTrue(n.handle_owner_edit_reply(n.ADMIN_ID, {"reply_to_message": reply}, name))
            with patch.dict(n.OWNER_PRODUCTS, {"new": n.OwnerProduct("New product", "$1.00", "ramzoon:new", "chatgpt", 0)}):
                n.icon_panel(n.ADMIN_ID)
            rows = send.call_args.kwargs["reply_markup"]["inline_keyboard"]
            labels = {item["callback_data"]: item["text"] for row in rows for item in row}
            self.assertIn("ChatGPT Renamed", labels[n.BOT_ICON_PREFIX + "choose:chatgpt"])
            self.assertIn("GPT Go Renamed", labels[n.BOT_ICON_PREFIX + "choose:go"])
            self.assertIn("New product", labels[n.BOT_ICON_PREFIX + "choose:new"])
            n.show_category(11, "en", "chatgpt")
            self.assertIn("GPT Go Renamed", send.call_args.kwargs["reply_markup"]["inline_keyboard"][1][0]["text"])

    def test_icon_reply_uses_product_id_after_a_rename(self):
        callback = {"id": "icon", "from": {"id": n.ADMIN_ID}, "data": n.BOT_ICON_PREFIX + "set:go",
                    "message": {"chat": {"id": n.ADMIN_ID, "type": "private"}}}

        def telegram_result(method, **params):
            return {"message_id": 77, "reply_markup": params.get("reply_markup", {})}

        with patch.object(n, "BOT_USERNAME", "SAU2030_bot"), patch.object(n, "telegram", side_effect=telegram_result) as send:
            n.process_update({"callback_query": callback})
            old_prompt = send.call_args.kwargs["text"]
            with n.db() as db:
                db.execute("INSERT INTO bot_state VALUES (?,?)", ("owner:product-title:ar:go", "جو الجديد"))
            reply = {"from": {"is_bot": True, "username": "SAU2030_bot"}, "message_id": 77, "text": old_prompt}
            message = {"reply_to_message": reply, "entities": [{"type": "custom_emoji", "custom_emoji_id": "123"}]}
            self.assertTrue(n.handle_icon_reply(message, n.ADMIN_ID))
            self.assertEqual(n.bot_icons()["go"], "123")
            self.assertIn("جو الجديد", str(send.call_args.kwargs["reply_markup"]))

    def offer(self, body="Offer SAVE20", when=0):
        with n.db() as db:
            return db.execute("INSERT INTO offer_campaigns(body,state,scheduled_at,created_by) VALUES (?,'scheduled',?,?)",
                              (body, when, n.ADMIN_ID)).lastrowid

    def test_offers_require_explicit_consent_and_recheck_before_dispatch(self):
        o = n.offer_campaigns
        for cid in (20, 21):
            o.consent(n, cid, True)
        campaign = self.offer()
        with patch.object(n, "telegram") as send:
            o.deliver(n)
            self.assertEqual(send.call_args.kwargs["chat_id"], 20)
            self.assertEqual(send.call_args.kwargs["text"], "Offer SAVE20")
            self.assertEqual(send.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "offers:optout")
            n.subscribe(21, False)
            o.consent(n, 22, True)  # Opt-in after audience was queued is for later campaigns.
            send.reset_mock()
            o.deliver(n)
            send.assert_not_called()
        with n.db() as db:
            self.assertEqual(dict(db.execute("SELECT cid,status FROM offer_deliveries WHERE campaign_id=?", (campaign,))),
                             {20: "sent", 21: "skipped"})
            self.assertEqual(db.execute("SELECT state FROM offer_campaigns WHERE id=?", (campaign,)).fetchone()[0], "finished")
        # Legacy subscribers 11/12 and new users are never implicitly opted in.

    def test_offers_honor_schedule_stop_and_persist_across_restarts(self):
        o = n.offer_campaigns
        o.consent(n, 20, True)
        campaign = self.offer(when=2000)
        with patch.object(o.time, "time", return_value=1000), patch.object(n, "telegram") as send:
            self.assertFalse(o.deliver(n))
            send.assert_not_called()
        with patch.object(n, "telegram"):
            o.action(n, n.ADMIN_ID, ["stop", str(campaign)])
        n.setup()
        with patch.object(o.time, "time", return_value=3000), patch.object(n, "telegram") as send:
            self.assertFalse(o.deliver(n))
            send.assert_not_called()

    def test_offer_edit_and_resume_only_send_unsent_recipients(self):
        o = n.offer_campaigns
        for cid in (20, 21):
            o.consent(n, cid, True)
        campaign = self.offer()
        with patch.object(n, "telegram", return_value={"message_id": 77}) as send:
            o.deliver(n)
            o.action(n, n.ADMIN_ID, ["edit", str(campaign)])
            self.assertFalse(o.deliver(n))
            o.reply(n, n.ADMIN_ID, {"reply_to_message": {"message_id": 77}}, "Updated SAVE30")
            o.action(n, n.ADMIN_ID, ["schedule", str(campaign)])
            o.reply(n, n.ADMIN_ID, {"reply_to_message": {"message_id": 77}}, "now")
            send.reset_mock()
            o.deliver(n)
            self.assertEqual(send.call_args.kwargs["chat_id"], 21)
            self.assertEqual(send.call_args.kwargs["text"], "Updated SAVE30")
            self.assertFalse(o.deliver(n))

    def test_offer_prompt_validates_riyadh_time_and_admin_identity(self):
        o = n.offer_campaigns
        with patch.object(n, "telegram", return_value={"message_id": 77}) as send:
            o.action(n, 11, ["new"])
            send.assert_not_called()
            o.action(n, n.ADMIN_ID, ["new"])
            message = {"reply_to_message": {"message_id": 77}}
            self.assertFalse(o.reply(n, 11, message, "Untrusted"))
            o.reply(n, n.ADMIN_ID, message, "Discount SAVE10")
            with n.db() as db:
                campaign = db.execute("SELECT id FROM offer_campaigns").fetchone()[0]
            o.action(n, n.ADMIN_ID, ["schedule", str(campaign)])
            o.reply(n, n.ADMIN_ID, message, "yesterday")
            with n.db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM offer_prompts").fetchone()[0], 1)
            o.reply(n, n.ADMIN_ID, message, "2099-01-01 18:30")
            with n.db() as db:
                stored = db.execute("SELECT scheduled_at,state FROM offer_campaigns").fetchone()
            self.assertEqual(n.datetime.fromtimestamp(stored[0], n.timezone.utc).hour, 15)
            self.assertEqual(stored[1], "scheduled")

    def test_offer_errors_retry_rate_limits_but_not_uncertain_uploads(self):
        o = n.offer_campaigns
        o.consent(n, 20, True)
        campaign = self.offer()
        with patch.object(n, "telegram", side_effect=n.TelegramError(429, retry_after=30)):
            o.deliver(n)
        with n.db() as db:
            self.assertEqual(db.execute("SELECT status FROM offer_deliveries").fetchone()[0], "pending")
            db.execute("UPDATE offer_deliveries SET retry_at=0")
        with patch.object(n, "telegram", side_effect=n.TelegramError(0)):
            o.deliver(n)
        n.setup()
        with patch.object(n, "telegram") as send:
            self.assertFalse(o.deliver(n))
            send.assert_not_called()
        with n.db() as db:
            self.assertEqual(db.execute("SELECT status FROM offer_deliveries").fetchone()[0], "uncertain")

    def test_offer_public_optin_and_optout_do_not_change_existing_customer_buttons(self):
        before = n.keyboard(11)
        with patch.object(n, "telegram") as send:
            n.process_update({"message": {"from": {"id": 11}, "chat": {"id": 11, "type": "private"}, "text": "/offers"}})
            self.assertIn("offers:optin", str(send.call_args.kwargs))
            for value, expected in (("offers:optin", 1), ("offers:optout", 0)):
                n.process_update({"callback_query": {"id": "consent", "from": {"id": 11}, "data": value}})
                with n.db() as db:
                    self.assertEqual(db.execute("SELECT allowed FROM offer_consent WHERE cid=11").fetchone()[0], expected)
        self.assertEqual(n.keyboard(11), before)

    def test_legacy_confirmation_opens_product_and_submits_no_order(self):
        callback = {"id": "callback", "from": {"id": 11}, "data": n.CONFIRM_ORDER + "395",
                    "message": {"message_id": 24, "chat": {"id": 11, "type": "private"}}}
        with patch.object(n, "telegram"), patch.object(n, "store_request", return_value=(200, self.catalog)) as request:
            n.process_update({"callback_query": callback})
        request.assert_called_once_with("/api/catalog")


if __name__ == "__main__":
    unittest.main()
