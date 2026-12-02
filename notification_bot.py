"""Ramzoon storefront notifications with a durable, opt-out-aware delivery queue."""
import hmac
import html
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import telegram_product_admin
import telegram_stock_admin

DATA = Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "/data"))
DATABASE = DATA / "soqid-notifications.sqlite3"
STORE_URL = os.getenv("STOREFRONT_URL", "").rstrip("/")
ADMIN_ID = int(os.getenv("NOTIFICATIONS_ADMIN_ID", "8386371522"))
BOT_USERNAME = ""
MINI_APP_READY = False
MAX_BODY = 16000


class TelegramError(Exception):
    def __init__(self, code, retry_after=0):
        super().__init__("Telegram request failed")
        self.code = code
        self.retry_after = retry_after


def mini_admin_ids():
    partners = os.getenv("TELEGRAM_CO_ADMIN_USER_IDS", "").split(",")
    return {ADMIN_ID, *(int(value) for entry in partners
                        if re.fullmatch(r"[1-9][0-9]{0,15}", value := entry.strip())
                        and int(value) < 2**52)}


def verified_mini_admin(init_data):
    token = os.getenv("BOT_TOKEN", "")
    if not token or not isinstance(init_data, str) or len(init_data) > 12000:
        return False
    try:
        fields = urllib.parse.parse_qsl(init_data, strict_parsing=True, max_num_fields=32, errors="strict")
        data = dict(fields)
        if len(data) != len(fields):
            return False
        expected = data.pop("hash")
        timestamp = int(data["auth_date"])
        now = int(time.time())
        if not re.fullmatch(r"[0-9a-f]{64}", expected) or not now - 3600 <= timestamp <= now + 60:
            return False
        check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
        secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
        if not hmac.compare_digest(hmac.digest(secret, check.encode(), "sha256").hex(), expected):
            return False
        user = json.loads(data["user"])
        return isinstance(user, dict) and type(user.get("id")) is int and user["id"] in mini_admin_ids()
    except (KeyError, ValueError):
        return False


def telegram(method, **params):
    request = urllib.request.Request(
        "https://api.telegram.org/bot" + os.environ["BOT_TOKEN"] + "/" + method,
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        try:
            body = json.load(error)
        except (ValueError, OSError):
            raise TelegramError(error.code) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise TelegramError(0) from None
    if not body.get("ok"):
        raise TelegramError(
            body.get("error_code", 0),
            body.get("parameters", {}).get("retry_after", 0),
        )
    return body.get("result")


def db():
    connection = sqlite3.connect(DATABASE, timeout=15)
    connection.execute("PRAGMA busy_timeout=15000")
    connection.row_factory = sqlite3.Row
    return connection


def load_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def setup():
    DATA.mkdir(parents=True, exist_ok=True)
    with db() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS subscribers (
                cid INTEGER PRIMARY KEY, language TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL,
                received_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS deliveries (
                event_id TEXT NOT NULL, cid INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                retry_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(event_id,cid)
            );
            CREATE TABLE IF NOT EXISTS bot_state (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            );
        """)
        migrated = connection.execute(
            "SELECT 1 FROM bot_state WHERE key='legacy_subscribers_imported'"
        ).fetchone()
        if migrated:
            return
        users = load_json(DATA / "users.json", [])
        languages = load_json(DATA / "languages.json", {})
        preferences = {}
        legacy_path = Path(os.getenv("STORE_STATE_PATH", str(DATA / "storefront.sqlite3")))
        if legacy_path.exists():
            with sqlite3.connect(legacy_path.as_uri() + "?mode=ro", uri=True) as legacy:
                tables = {row[0] for row in legacy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "advertising_preferences" in tables:
                    preferences = dict(legacy.execute("SELECT cid,enabled FROM advertising_preferences"))
                if "preferences" in tables:
                    languages.update({str(cid): language for cid, language in legacy.execute("SELECT cid,lang FROM preferences")})
        for value in users:
            try:
                cid = int(value)
            except (ValueError, TypeError):
                continue
            if cid <= 0:
                continue
            language = "en" if languages.get(str(cid)) == "en" else "ar"
            connection.execute(
                "INSERT OR IGNORE INTO subscribers(cid,language,enabled) VALUES (?,?,?)",
                (cid, language, int(bool(preferences.get(cid, 1)))),
            )
        connection.execute(
            "INSERT INTO bot_state(key,value) VALUES ('legacy_subscribers_imported','1')"
        )


def preference(cid):
    with db() as connection:
        row = connection.execute(
            "SELECT language,enabled FROM subscribers WHERE cid=?", (cid,)
        ).fetchone()
    return (row["language"], bool(row["enabled"])) if row else ("ar", False)


def subscribe(cid, enabled, language=None):
    current_language, _ = preference(cid)
    language = language if language in ("ar", "en") else current_language
    with db() as connection:
        connection.execute(
            "INSERT INTO subscribers(cid,language,enabled) VALUES (?,?,?) "
            "ON CONFLICT(cid) DO UPDATE SET language=excluded.language,enabled=excluded.enabled",
            (cid, language, int(enabled)),
        )


def store_link(product_id=None):
    return STORE_URL + ("/?product=" + urllib.parse.quote(product_id, safe="") if product_id else "/")


BOT_ICON_LABELS = {
    "stock-buy": "شراء الآن في إعلان المخزون",
    "store": "افتح المتجر",
    "enable": "تفعيل الإشعارات",
    "disable": "إيقاف الإشعارات",
    "language": "اللغة",
}
BOT_ICON_PREFIX = "bot-icons:"
BOT_ICON_PROMPT = "أيقونة زر «{}»\nرد على هذه الرسالة بإيموجي مخصص واحد من باقة تيليجرام."


def bot_icons():
    with db() as connection:
        return {
            row["key"].removeprefix(BOT_ICON_PREFIX): row["value"]
            for row in connection.execute("SELECT key,value FROM bot_state WHERE key LIKE 'bot-icons:%'")
        }


def icon_panel(cid):
    icons = bot_icons()
    rows = [
        [{"text": f"{'✅' if key in icons else '▫️'} {label}",
          "callback_data": f"{BOT_ICON_PREFIX}choose:{key}"}]
        for key, label in BOT_ICON_LABELS.items()
    ]
    telegram("sendMessage", chat_id=cid, text="🎛️ لوحة البوت\nاختر الزر اللي تبي تغيّر أيقونته.",
             reply_markup={"inline_keyboard": rows})


def handle_icon_callback(callback, cid, value):
    if cid != ADMIN_ID or callback.get("message", {}).get("chat", {}).get("type") != "private":
        telegram("answerCallbackQuery", callback_query_id=callback["id"], text="هذه اللوحة للمالك فقط.")
        return
    telegram("answerCallbackQuery", callback_query_id=callback["id"])
    action, _, key = value.removeprefix(BOT_ICON_PREFIX).partition(":")
    if action == "open":
        icon_panel(cid)
    elif action == "choose" and key in BOT_ICON_LABELS:
        label = BOT_ICON_LABELS[key]
        telegram("sendMessage", chat_id=cid, text=f"إعداد أيقونة زر «{label}».",
                 reply_markup={"inline_keyboard": [
                     [{"text": "اختيار أيقونة", "callback_data": f"{BOT_ICON_PREFIX}set:{key}"}],
                     [{"text": "إرجاع الأيقونة الأصلية", "callback_data": f"{BOT_ICON_PREFIX}reset:{key}"}],
                 ]})
    elif action == "set" and key in BOT_ICON_LABELS:
        telegram("sendMessage", chat_id=cid, text=BOT_ICON_PROMPT.format(BOT_ICON_LABELS[key]),
                 reply_markup={"force_reply": True})
    elif action == "reset" and key in BOT_ICON_LABELS:
        with db() as connection:
            connection.execute("DELETE FROM bot_state WHERE key=?", (BOT_ICON_PREFIX + key,))
        icon_panel(cid)


def handle_icon_reply(message, cid):
    reply = message.get("reply_to_message", {})
    sender = reply.get("from", {})
    if not sender.get("is_bot") or sender.get("username", "").lower() != BOT_USERNAME.lower():
        return False
    for key, label in BOT_ICON_LABELS.items():
        if reply.get("text") != BOT_ICON_PROMPT.format(label):
            continue
        ids = [
            entity["custom_emoji_id"] for entity in message.get("entities", [])
            if entity.get("type") == "custom_emoji" and entity.get("custom_emoji_id")
        ]
        if len(ids) != 1:
            telegram("sendMessage", chat_id=cid, text="أرسل إيموجي مخصص واحد من باقة تيليجرام ردًا على رسالة الاختيار.")
            return True
        icon_id = ids[0]
        try:
            preview = telegram("sendMessage", chat_id=cid, text="معاينة الأيقونة على الزر.",
                               reply_markup={"inline_keyboard": [[{
                                   "text": label, "icon_custom_emoji_id": icon_id,
                                   "callback_data": BOT_ICON_PREFIX + "preview"
                               }]]})
            buttons = preview.get("reply_markup", {}).get("inline_keyboard", []) if isinstance(preview, dict) else []
            accepted = any(button.get("icon_custom_emoji_id") == icon_id for row in buttons for button in row)
        except TelegramError as error:
            if error.code != 400:
                raise
            accepted = False
        if not accepted:
            telegram("sendMessage", chat_id=cid,
                     text="تيليجرام ما قبل الأيقونة على الزر. جرّب إيموجي مخصص آخر وتأكد من أهلية البوت.")
            return True
        with db() as connection:
            connection.execute(
                "INSERT INTO bot_state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (BOT_ICON_PREFIX + key, icon_id),
            )
        telegram("sendMessage", chat_id=cid, text="تم حفظ الأيقونة. أرسل /start لتشوف الأزرار بعد التعديل.")
        return True
    return False


def mini_admin_button(cid, english, receipt=None):
    url = STORE_URL + "/admin"
    bot_id = os.getenv("BOT_TOKEN", "").partition(":")[0]
    secret = os.getenv("STOCK_NOTIFICATIONS_SECRET", "")
    if bot_id.isascii() and bot_id.isdecimal() and len(secret) >= 24:
        context = f"{bot_id}.{cid}.{int(time.time())}"
        signature = hmac.digest(secret.encode(), f"telegram-admin-launch:v1:{context}".encode(), "sha256").hex()
        url += f"?tg_admin={context}.{signature}"
    if receipt:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode({"review": receipt})
    return {"text": "⚙️ Administration" if english else "⚙️ لوحة التحكم", "web_app": {"url": url}}


def open_mini_admin(cid):
    english = preference(cid)[0] == "en"
    if cid not in mini_admin_ids():
        text = (f"This Telegram account is not registered as a store admin. Your Telegram ID: {cid}"
                if english else f"حساب تيليجرام هذا غير مسجّل كمشرف للمتجر. رقم حسابك في تيليجرام: {cid}")
        return telegram("sendMessage", chat_id=cid, text=text)
    text = ("Open the panel with your Telegram account." if english
            else "اضغط الزر لفتح لوحة التحكم بحساب تيليجرام الحالي.")
    return telegram("sendMessage", chat_id=cid, text=text,
                    reply_markup={"inline_keyboard": [[mini_admin_button(cid, english)]]})


def read_state(key):
    with db() as connection:
        row = connection.execute("SELECT value FROM bot_state WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def write_state(key, value):
    with db() as connection:
        if value is None:
            connection.execute("DELETE FROM bot_state WHERE key=?", (key,))
        else:
            connection.execute("""INSERT INTO bot_state(key,value) VALUES (?,?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, json.dumps(value)))


def button(text, **options):
    return {"text": text, **options}


def send_menu(cid, text, rows):
    return telegram("sendMessage", chat_id=cid, text=text, reply_markup={"inline_keyboard": rows})


def usd_amount(cents):
    return f"${cents // 100}.{cents % 100:02d}"


def set_menu_label(label):
    telegram("setChatMenuButton", menu_button={
        "type": "web_app", "text": label, "web_app": {"url": store_link()}
    })


def admin_panel(cid):
    edit = {**mini_admin_button(cid, False), "text": "✏️ تعديل المنتجات وإعدادات المتجر"}
    rows = [
        [button("➕ إضافة منتج", callback_data="product"), button("📦 إضافة مخزون", callback_data="stock:open")],
        [edit],
    ]
    if cid == ADMIN_ID:
        rows.extend([[button("🏷️ تغيير اسم زر المتجر", callback_data="manage:menu")],
                     [button("🎨 أيقونات البوت والإعلانات", callback_data=BOT_ICON_PREFIX + "open")]])
    return send_menu(cid, "لوحة التحكم · Ai Digital", rows)


def handle_store_admin(callback, cid, value):
    if (cid not in mini_admin_ids()
            or callback.get("message", {}).get("chat", {}).get("type") != "private"
            or callback["message"]["chat"].get("id") != cid):
        return telegram("answerCallbackQuery", callback_query_id=callback["id"], text="لوحة خاصة بالمشرف.")
    telegram("answerCallbackQuery", callback_query_id=callback["id"])
    action, *args = value.split(":")
    if action == "admin":
        return admin_panel(cid)
    if action in ("stock", "product"):
        module = telegram_stock_admin if action == "stock" else telegram_product_admin
        return module.action(sys.modules[__name__], cid, args)
    if value == "manage:menu" and cid == ADMIN_ID:
        prompt = telegram("sendMessage", chat_id=cid, text="رد باسم زر المتجر الجديد، من 1 إلى 32 حرفًا.",
                          reply_markup={"force_reply": True})
        write_state("store-menu-prompt", prompt["message_id"])


def update_menu_label(cid, message, text):
    target = read_state("store-menu-prompt")
    if not target or message.get("reply_to_message", {}).get("message_id") != target:
        return False
    if not 1 <= len(text) <= 32 or any(ord(char) < 32 for char in text):
        telegram("sendMessage", chat_id=cid, text="أرسل اسمًا من 1 إلى 32 حرفًا في سطر واحد.")
        return True
    try:
        set_menu_label(text)
    except TelegramError:
        telegram("sendMessage", chat_id=cid, text="تعذر تحديث الزر. جرّب اسمًا أقصر.")
        return True
    write_state("store-menu-label", text)
    write_state("store-menu-prompt", None)
    admin_panel(cid)
    return True


def keyboard(cid, custom_icons=True):
    language, enabled = preference(cid)
    english = language == "en"
    rows = [
        [{"text": "🛍️ Open Ramzoon" if english else "🛍️ افتح متجر رمزون", "web_app": {"url": store_link()}, "style": "primary"}],
        [{"text": ("🔕 Stop notifications" if english else "🔕 إيقاف الإشعارات") if enabled else
                  ("🔔 Enable notifications" if english else "🔔 تفعيل الإشعارات"),
          "callback_data": "notifications:off" if enabled else "notifications:on",
          "style": "danger" if enabled else "success"}],
        [{"text": "🌐 العربية" if english else "🌐 English", "callback_data": "notifications:language"}],
    ]
    if custom_icons:
        icons = bot_icons()
        for row, key in zip(rows, ("store", "disable" if enabled else "enable", "language")):
            if key in icons:
                action_button = row[0]
                action_button["text"] = action_button["text"].split(" ", 1)[1]
                action_button["icon_custom_emoji_id"] = icons[key]
    if cid == ADMIN_ID:
        rows.append([{"text": "🎛️ Bot settings" if english else "🎛️ لوحة البوت",
                      "callback_data": BOT_ICON_PREFIX + "open"}])
    if cid in mini_admin_ids():
        rows.append([button("⚙️ Administration" if english else "⚙️ لوحة التحكم", callback_data="admin")])
    return {"inline_keyboard": rows}


def welcome(cid):
    language, enabled = preference(cid)
    english = language == "en"
    text = (
        "👋 Welcome to Ramzoon!\nTap Open Ramzoon to browse and shop. New stock announcements will appear here.\n\n"
        + ("Notifications enabled." if enabled else "Notifications paused.")
        if english else
        "👋 يا هلا بك في رمزون!\nاضغط «افتح متجر رمزون» وخذ لك جولة بين الاشتراكات. التصفح والشراء من الموقع، وهنا توصلك أخبار الدفعات الجديدة. ✨\n\n"
        + ("الإشعارات مفعّلة." if enabled else "الإشعارات متوقفة.")
    )
    markup = keyboard(cid)
    try:
        telegram("sendMessage", chat_id=cid, text=text, reply_markup=markup)
    except TelegramError as error:
        if error.code != 400 or not any("icon_custom_emoji_id" in row[0] for row in markup["inline_keyboard"]):
            raise
        telegram("sendMessage", chat_id=cid, text=text, reply_markup=keyboard(cid, custom_icons=False))


def process_update(update):
    callback = update.get("callback_query")
    if callback:
        cid = callback.get("from", {}).get("id")
        if not isinstance(cid, int) or cid <= 0:
            return
        value = callback.get("data", "")
        if value in ("admin", "product") or value.startswith(("manage:", "stock:", "product:")):
            return handle_store_admin(callback, cid, value)
        if value.startswith(BOT_ICON_PREFIX):
            handle_icon_callback(callback, cid, value)
            return
        language, enabled = preference(cid)
        if value in ("notifications:off", "ads:stop"):
            subscribe(cid, False)
        elif value == "notifications:on":
            subscribe(cid, True)
        elif value == "notifications:language":
            subscribe(cid, enabled, "ar" if language == "en" else "en")
        telegram("answerCallbackQuery", callback_query_id=callback["id"])
        welcome(cid)
        return
    message = update.get("message", {})
    if message.get("chat", {}).get("type") != "private":
        return
    cid = message["chat"]["id"]
    text = str(message.get("text", "")).strip()
    command = text.split(maxsplit=1)[0].split("@")[0] if text else ""
    if command in ("/admin", "/myid") or (command == "/start" and text.split()[1:] == ["admin"]):
        if message.get("from", {}).get("id") != cid:
            return
        if command == "/myid":
            return telegram("sendMessage", chat_id=cid, text=f"Telegram ID: {cid}")
        return admin_panel(cid) if cid in mini_admin_ids() else open_mini_admin(cid)
    if cid in mini_admin_ids() and message.get("from", {}).get("id") == cid:
        if cid == ADMIN_ID and update_menu_label(cid, message, text):
            return
        if telegram_stock_admin.reply(sys.modules[__name__], cid, message, text):
            return
        if telegram_product_admin.reply(sys.modules[__name__], cid, message, text):
            return
    if cid == ADMIN_ID and message.get("from", {}).get("id") == ADMIN_ID:
        if command == "/botadmin":
            icon_panel(cid)
            return
        if handle_icon_reply(message, cid):
            return
    if command == "/start":
        language = message.get("from", {}).get("language_code", "ar")
        subscribe(cid, True, "en" if language.startswith("en") else "ar")
    elif command == "/stop":
        subscribe(cid, False)
    elif command == "/language":
        language, enabled = preference(cid)
        subscribe(cid, enabled, "ar" if language == "en" else "en")
    welcome(cid)


def validate_event(data):
    if not isinstance(data, dict):
        raise ValueError("event")
    for key in ("id", "product_id"):
        if not isinstance(data.get(key), str) or not 1 <= len(data[key]) <= 80:
            raise ValueError(key)
    name = data.get("name")
    if not isinstance(name, list) or len(name) != 2 or not all(
        isinstance(value, str) and 0 < len(value) <= 160 for value in name
    ):
        raise ValueError("name")
    for key in ("added", "stock", "price_cents"):
        if type(data.get(key)) is not int or not 0 <= data[key] <= 10_000_000:
            raise ValueError(key)
    if data["added"] <= 0 or data["stock"] < data["added"]:
        raise ValueError("stock")
    event = {key: data[key] for key in ("id", "product_id", "name", "added", "stock", "price_cents")}
    if data.get("photo") is True:
        event["photo"] = True
    return event


def queue_event(data):
    encoded = json.dumps(data, ensure_ascii=False, sort_keys=True)
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT payload FROM events WHERE id=?", (data["id"],)).fetchone()
        if row:
            if row["payload"] != encoded:
                raise ValueError("event_id_conflict")
            return
        connection.execute(
            "INSERT INTO events(id,payload,received_at) VALUES (?,?,?)",
            (data["id"], encoded, int(time.time())),
        )
        connection.execute(
            "INSERT INTO deliveries(event_id,cid) SELECT ?,cid FROM subscribers WHERE enabled=1",
            (data["id"],),
        )


def notification(data, language):
    english = language == "en"
    title = html.escape(data["name"][1 if english else 0])
    amount = "$" + usd_amount(data["price_cents"])[1:]
    text = (
        f"📦 <b>Ai Digital · Stock update</b>\n\n<b>{title}</b>\n➕ Added: {data['added']}\n"
        f"✅ Available now: {data['stock']}\n💵 Price: {amount}"
        if english else
        f"📦 <b>Ai Digital · دفعة جديدة</b>\n\n<b>{title}</b>\n➕ تمت الإضافة: {data['added']}\n"
        f"✅ الكمية المتوفرة حاليًا: {data['stock']}\n💵 السعر: {amount}"
    )
    return {
        "text": text,
        "parse_mode": "HTML",
        "reply_markup": {"inline_keyboard": [
            [{"text": "🛒 Buy now" if english else "🛒 شراء الآن", "style": "primary", "web_app": {"url": store_link(data["product_id"])}}],
            [{"text": "Stop notifications" if english else "إيقاف الإشعارات", "callback_data": "notifications:off"}],
        ]},
    }


def send_stock_announcement(cid, data, language):
    card = notification(data, language)
    if data.get("photo"):
        photo_url = STORE_URL + "/product-image/" + urllib.parse.quote(data["product_id"], safe="")
        photo_card = {**card, "caption": card["text"]}
        del photo_card["text"]
        try:
            return telegram("sendPhoto", chat_id=cid, photo=photo_url, **photo_card)
        except TelegramError as error:
            if error.code != 400:
                raise
    custom_icon = bot_icons().get("stock-buy")
    if custom_icon:
        action = card["reply_markup"]["inline_keyboard"][0][0]
        fallback = action["text"]
        action["text"] = fallback.split(" ", 1)[1]
        action["icon_custom_emoji_id"] = custom_icon
        try:
            return telegram("sendMessage", chat_id=cid, **card)
        except TelegramError as error:
            if error.code != 400:
                raise
            action.pop("icon_custom_emoji_id")
            action["text"] = fallback
    return telegram("sendMessage", chat_id=cid, **card)


def deliver_one():
    with db() as connection:
        row = connection.execute(
            "SELECT d.event_id,d.cid,e.payload,s.language,s.enabled "
            "FROM deliveries d JOIN events e ON e.id=d.event_id "
            "JOIN subscribers s ON s.cid=d.cid "
            "WHERE d.status='pending' AND d.retry_at<=? ORDER BY e.received_at,d.cid LIMIT 1",
            (int(time.time()),),
        ).fetchone()
    if not row:
        return False
    status = "skipped"
    retry_at = 0
    if row["enabled"]:
        try:
            send_stock_announcement(row["cid"], json.loads(row["payload"]), row["language"])
            status = "sent"
        except TelegramError as error:
            if error.code in (400, 403):
                status = "unavailable"
                if error.code == 403:
                    subscribe(row["cid"], False)
            else:
                status = "pending"
                retry_at = int(time.time()) + max(15, min(error.retry_after, 3600))
    with db() as connection:
        connection.execute(
            "UPDATE deliveries SET status=?,retry_at=? WHERE event_id=? AND cid=?",
            (status, retry_at, row["event_id"], row["cid"]),
        )
    return True


def delivery_loop():
    while True:
        try:
            worked = deliver_one()
            time.sleep(0.06 if worked else 1)
        except Exception as error:
            print("Notification worker error:", type(error).__name__, flush=True)
            time.sleep(5)


def store_request(path, body=None):
    headers = {"User-Agent": "AiDigitalBot/1.0"}
    if body is not None:
        headers.update({"Content-Type": "application/json",
                        "Authorization": "Bearer " + os.environ["STOCK_NOTIFICATIONS_SECRET"]})
    request = urllib.request.Request(STORE_URL + path, data=None if body is None else json.dumps(body).encode(),
                                     headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, {}
    except (OSError, ValueError):
        return 503, {}


def pull_stock_announcements():
    status, result = store_request("/internal/stock-events", {})
    if status != 200:
        return
    for item in result.get("events", []):
        event = validate_event(item)
        queue_event(event)
        store_request("/internal/stock-events", {"ack": event["id"]})


def website_topup_request(route, body):
    request = urllib.request.Request(
        STORE_URL + "/internal/topups/" + route,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "AiDigitalBot/1.0",
                 "Authorization": "Bearer " + os.environ["STOCK_NOTIFICATIONS_SECRET"]},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.load(response)


def website_topup_config():
    keys = {"binance": "PAYMENT_BINANCE_PAY_ID", "bybit": "PAYMENT_BYBIT_PAY_ID",
            "bep20": "PAYMENT_USDT_BEP20", "trc20": "PAYMENT_USDT_TRC20", "ton": "PAYMENT_USDT_TON"}
    methods = []
    for method, variable in keys.items():
        address = os.getenv(variable, "").strip()
        if address:
            methods.append({"id": method, "address": address})
    memo = os.getenv("PAYMENT_USDT_TON_MEMO", "").strip()
    if memo and methods and methods[-1]["id"] == "ton":
        methods[-1]["memo"] = memo
    bot_id = os.environ["BOT_TOKEN"].partition(":")[0]
    return {"bot_id": bot_id, "methods": methods, "admin_ids": [str(cid) for cid in sorted(mini_admin_ids())]}


def send_website_topup_alerts():
    alerts = website_topup_request("alerts", {"operation": "list"}).get("topups", [])
    for alert in alerts:
        receipt = alert["id"]
        key = "website-topup-alert:" + receipt
        with db() as connection:
            already_sent = connection.execute("SELECT 1 FROM bot_state WHERE key=?", (key,)).fetchone()
        if not already_sent:
            button = mini_admin_button(ADMIN_ID, False, receipt)
            button["text"] = "فتح الإيصال • قبول أو رفض"
            telegram("sendMessage", chat_id=ADMIN_ID,
                     text=f"💳 وصل إيصال تحويل من الموقع\nالعميل: {alert['telegram_id']}\nطريقة الدفع: {alert['name']}",
                     reply_markup={"inline_keyboard": [[button]]}, protect_content=True)
            with db() as connection:
                connection.execute("INSERT OR IGNORE INTO bot_state(key,value) VALUES (?,'sent')", (key,))
        website_topup_request("alerts", {"operation": "ack", "id": receipt})
        with db() as connection:
            connection.execute("DELETE FROM bot_state WHERE key=?", (key,))


def website_topup_loop():
    next_sync = 0
    while True:
        try:
            if time.monotonic() >= next_sync:
                website_topup_request("config", website_topup_config())
                next_sync = time.monotonic() + 120
            send_website_topup_alerts()
            pull_stock_announcements()
        except (OSError, ValueError, TelegramError) as error:
            print("Website top-up retry:", type(error).__name__, flush=True)
        time.sleep(12)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authenticated(self):
        expected = "Bearer " + os.getenv("STOCK_NOTIFICATIONS_SECRET", "")
        return len(expected) > 20 and hmac.compare_digest(
            self.headers.get("Authorization", "").encode(), expected.encode()
        )

    def do_GET(self):
        if self.path == "/health":
            return self.respond(200, {"status": "ok", "mode": "notifications", "bot": BOT_USERNAME, "mini_app": MINI_APP_READY})
        if self.path == "/internal/notifications" and self.authenticated():
            with db() as connection:
                pending = connection.execute("SELECT count(*) FROM deliveries WHERE status='pending'").fetchone()[0]
                subscribed = connection.execute("SELECT count(*) FROM subscribers WHERE enabled=1").fetchone()[0]
            return self.respond(200, {"pending": pending, "subscribed": subscribed, "mode": "notifications"})
        self.respond(404, {"error": "not_found"})

    def do_POST(self):
        if self.path not in ("/stock-notifications", "/internal/telegram-admin"):
            return self.respond(404, {"error": "not_found"})
        if not self.authenticated():
            return self.respond(401, {"error": "unauthorized"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self.respond(413, {"error": "invalid_length"})
            data = json.loads(self.rfile.read(length))
            if self.path == "/internal/telegram-admin":
                allowed = isinstance(data, dict) and verified_mini_admin(data.get("init_data"))
                return self.respond(200 if allowed else 403, {"authorized": allowed})
            data = validate_event(data)
            if self.headers.get("X-Notification-Dry-Run") == "1":
                return self.respond(200, {"validated": True})
            queue_event(data)
        except (ValueError, UnicodeError):
            return self.respond(400, {"error": "invalid_event"})
        except sqlite3.Error:
            return self.respond(503, {"error": "queue_unavailable"})
        self.respond(202, {"queued": True, "id": data["id"]})


def main():
    global BOT_USERNAME, MINI_APP_READY
    if not os.getenv("BOT_TOKEN") or len(os.getenv("STOCK_NOTIFICATIONS_SECRET", "")) < 24:
        raise RuntimeError("Notification service credentials are missing")
    if not STORE_URL.startswith("https://"):
        raise RuntimeError("STOREFRONT_URL must use HTTPS")
    setup()
    identity = telegram("getMe")
    BOT_USERNAME = identity["username"]
    if BOT_USERNAME.lower() != "sau2030_bot":
        raise RuntimeError("Notification mode is restricted to SAU2030_bot")
    telegram("deleteWebhook", drop_pending_updates=False)
    telegram("setMyName", name="رمزون | RAMZOON")
    telegram("setMyDescription", description="إشعارات مخزون رمزون وتحديثات المنتجات. افتح المتجر للتصفح والطلب.")
    telegram("setMyShortDescription", short_description="رمزون — إشعارات المخزون ورابط المتجر")
    telegram("setMyCommands", commands=[
        {"command": "start", "description": "المتجر والإشعارات | Store and notifications"},
        {"command": "admin", "description": "لوحة التحكم | Administration"},
        {"command": "myid", "description": "رقم حساب تيليجرام | Telegram ID"},
        {"command": "stop", "description": "إيقاف الإشعارات | Stop notifications"},
        {"command": "language", "description": "اللغة | Language"},
    ])
    set_menu_label(read_state("store-menu-label") or "🛍️ افتح متجر رمزون")
    menu = telegram("getChatMenuButton")
    MINI_APP_READY = menu.get("type") == "web_app" and menu.get("web_app", {}).get("url") == store_link()
    if not MINI_APP_READY:
        raise RuntimeError("Telegram Mini App menu was not configured")
    server = ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "8080"))), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="notification-http").start()
    threading.Thread(target=delivery_loop, daemon=True, name="notification-delivery").start()
    threading.Thread(target=website_topup_loop, daemon=True, name="website-topup-alerts").start()
    with db() as connection:
        row = connection.execute("SELECT value FROM bot_state WHERE key='offset'").fetchone()
        offset = int(row["value"]) if row else 0
    print("Ramzoon notification mode ready:", BOT_USERNAME, flush=True)
    while True:
        try:
            updates = telegram("getUpdates", offset=offset, timeout=25, allowed_updates=["message", "callback_query"])
            for update in updates:
                try:
                    process_update(update)
                except TelegramError as error:
                    if error.code not in (400, 403):
                        raise
                offset = update["update_id"] + 1
                with db() as connection:
                    connection.execute(
                        "INSERT INTO bot_state(key,value) VALUES ('offset',?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(offset),)
                    )
        except Exception as error:
            print("Notification polling retry:", type(error).__name__, flush=True)
            time.sleep(3)


if __name__ == "__main__":
    main()
