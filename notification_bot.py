"""Ramzoon storefront notifications with a durable, opt-out-aware delivery queue."""
import hashlib
import hmac
import html
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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


def telegram(method, *, _animation_upload=None, **params):
    if _animation_upload is None:
        payload, content_type = json.dumps(params).encode(), "application/json"
    else:
        boundary = uuid.uuid4().hex
        parts = []
        for key, value in params.items():
            value = json.dumps(value) if isinstance(value, (dict, list)) else str(value)
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="animation"; filename="welcome.mp4"\r\n'
                     'Content-Type: video/mp4\r\n\r\n'.encode())
        parts.extend((_animation_upload.read_bytes(), f'\r\n--{boundary}--\r\n'.encode()))
        payload = b"".join(parts)
        content_type = f"multipart/form-data; boundary={boundary}"
    request = urllib.request.Request(
        "https://api.telegram.org/bot" + os.environ["BOT_TOKEN"] + "/" + method,
        data=payload,
        headers={"Content-Type": content_type},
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


CATALOG_PREFIX = "shop:"
CATEGORY_ICONS = {
    "gpt": "🤖", "gemini": "✨", "canva": "🎨", "claude": "✳️",
    "grok": "✖️", "gamma": "📊", "capcut": "🎬", "spotify": "🎵",
    "duolingo": "🦉", "netflix": "📺", "figma": "🖌️", "cursor": "💻",
    "elevenlabs": "🎙️", "heygen": "🎥", "veo": "🎥", "kling": "🎥",
}
WELCOME_ANIMATION = Path(__file__).resolve().parent / "assets" / "ramzoon-welcome-ai.mp4"


def catalog_ref(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def live_catalog():
    request = urllib.request.Request(STORE_URL + "/api/catalog", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            data = json.loads(response.read(1_000_001))
        categories = {catalog_ref(item["id"]): item for item in data["categories"]}
        products = {catalog_ref(key): {**item, "id": key} for key, item in data["products"].items()
                    if not item.get("hidden")}
        return categories, products
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def restore_legacy_category_icons():
    legacy_path = Path(os.getenv("STORE_STATE_PATH", str(DATA / "storefront.sqlite3"))).resolve()
    if not legacy_path.is_file():
        return
    with db() as connection:
        flag = "catalog-legacy-icons-restored"
        if connection.execute("SELECT 1 FROM bot_state WHERE key=?", (flag,)).fetchone():
            return
        try:
            with sqlite3.connect(legacy_path.as_uri() + "?mode=ro", uri=True) as legacy:
                rows = legacy.execute("SELECT pid, custom_emoji_id FROM category_icons").fetchall()
        except sqlite3.Error:
            return
        icons = {key: str(icon) for key, icon in rows if key and str(icon).isdigit()}
        if "chatgpt" in icons:
            icons.setdefault("gpt", icons["chatgpt"])
        connection.executemany("INSERT OR IGNORE INTO bot_state(key,value) VALUES (?,?)", [
            (BOT_ICON_PREFIX + "cat-" + catalog_ref(key), icon) for key, icon in icons.items()
        ])
        connection.execute("INSERT OR IGNORE INTO bot_state(key,value) VALUES (?,?)", (flag, "1"))


def one_button(text, action, **appearance):
    return {"text": text, "callback_data": CATALOG_PREFIX + action, **appearance}


def mini_button(english, product_id=None):
    label = ("Open product in Mini App" if english else "افتح المنتج في الميني آب") if product_id else (
        "🛍️ Open Ramzoon" if english else "🛍️ افتح متجر رمزون"
    )
    return {"text": label, "web_app": {"url": store_link(product_id)}, "style": "primary"}


def send_chat(method, cid, rows, **params):
    def send(keyboard):
        return telegram(method, chat_id=cid, reply_markup={"inline_keyboard": keyboard}, **params)

    try:
        return send(rows)
    except TelegramError as error:
        if error.code != 400 or not any("icon_custom_emoji_id" in button for row in rows for button in row):
            raise
        return send([[{key: value for key, value in button.items() if key != "icon_custom_emoji_id"}
                      for button in row] for row in rows])


def available(product):
    return not product.get("stock_pending") and product.get("stock", 0) > 0


def translated(product, field, english):
    value = product.get(field, ["", ""])
    return value[int(english)] or value[0]


def category_rows(snapshot, english):
    categories, products = snapshot
    available_categories = {item.get("category") for item in products.values() if available(item)}
    icons = bot_icons()
    buttons = []
    for ref, category in categories.items():
        category_id = category["id"]
        name = category["name"]
        emoji = icons.get("cat-" + ref)
        prefix = CATEGORY_ICONS.get(category_id, "▫️")
        appearance = {"icon_custom_emoji_id": emoji} if emoji else {}
        buttons.append(one_button(name if emoji else f"{prefix} {name}", "category:" + ref,
                                  style="success" if category_id in available_categories else "danger", **appearance))
    return [buttons[i:i + 3] for i in range(0, len(buttons), 3)]


def show_catalog(cid, action, ref=""):
    english = preference(cid)[0] == "en"
    home = one_button("↩️ All categories" if english else "↩️ جميع الأقسام", "home")
    payment = one_button("💳 Payment & wallet" if english else "💳 الدفع والمحفظة", "pay")
    if action == "pay" and not ref:
        text = ("The store offers a wallet, but funding and payments have not been activated yet."
                if english else "المحفظة موجودة في المتجر، وتفعيل شحن الرصيد والدفع ما تم إلى الآن.")
        send_chat("sendMessage", cid, [[mini_button(english)], [home]], text=text)
        return
    snapshot = live_catalog()
    if snapshot is None:
        text = "Catalog temporarily unavailable." if english else "تعذّر تحميل أقسام المتجر الآن."
        send_chat("sendMessage", cid, [[mini_button(english)], [home]], text=text)
        return
    categories, products = snapshot
    category = categories.get(ref)
    product = products.get(ref)
    if action == "category" and category:
        items = [(key, item) for key, item in products.items() if item.get("category") == category["id"]]
        rows = [[one_button(f'{translated(item, "name", english)[:55]} · ${item["price"]:.2f}',
                            "product:" + key, style="success" if available(item) else "danger")]
                for key, item in items]
        text = category["name"]
        if not items:
            text += "\n" + ("Products will be added soon." if english else "بتنضاف منتجات هذا القسم قريبًا.")
        send_chat("sendMessage", cid, rows + [[home]], text=text)
    elif action in ("product", "pay") and product:
        is_available = available(product)
        title = translated(product, "name", english)
        if action == "product":
            stock = (f"Available: {product['stock']}" if english else f"متوفر: {product['stock']}") if is_available else (
                "Currently unavailable" if english else "غير متوفر حاليًا")
            text = "\n".join((title, f"${product['price']:.2f} · {translated(product, 'period', english)}", stock,
                              "", translated(product, "desc", english)[:3000]))
        else:
            status = ("Payments have not been activated yet." if english else "الدفع غير مفعّل إلى الآن.") if is_available else (
                "This product is currently unavailable." if english else "هذا المنتج غير متوفر حاليًا.")
            text = f"{title}\n{status}"
        product_button = mini_button(english, product["id"])
        parent = one_button("↩️ Back" if english else "↩️ رجوع", "category:" + catalog_ref(product["category"]))
        rows = [[product_button], [parent]]
        if action == "product" and is_available:
            payment["callback_data"] += ":" + ref
            rows.insert(1, [payment])
        send_chat("sendMessage", cid, rows, text=text)
    else:
        text = "Ramzoon categories" if english else "أقسام رمزون"
        send_chat("sendMessage", cid, category_rows(snapshot, english) + [[mini_button(english)], [payment]], text=text)


def welcome_video(cid, text, rows):
    if not WELCOME_ANIMATION.is_file():
        return False
    key = "welcome-video:" + format(WELCOME_ANIMATION.stat().st_size, "x")
    with db() as connection:
        saved = connection.execute("SELECT value FROM bot_state WHERE key=?", (key,)).fetchone()
    try:
        params = {"caption": text, "width": 768, "height": 432, "duration": 8}
        if saved:
            params["animation"] = saved["value"]
        else:
            params["_animation_upload"] = WELCOME_ANIMATION
        result = send_chat("sendAnimation", cid, rows, **params)
        file_id = result.get("animation", {}).get("file_id")
    except TelegramError as error:
        if error.code not in (0, 400, 403, 413):
            raise
        if saved and error.code == 400:
            with db() as connection:
                connection.execute("DELETE FROM bot_state WHERE key=?", (key,))
        return False
    if file_id and not saved:
        with db() as connection:
            connection.execute("INSERT OR IGNORE INTO bot_state(key,value) VALUES (?,?)", (key, file_id))
    return True


BOT_ICON_LABELS = {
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


def category_icon_labels():
    snapshot = live_catalog()
    if not snapshot:
        return {}
    return {"cat-" + key: category["name"] for key, category in snapshot[0].items()}


def icon_panel(cid, *, categories_only=False):
    icons = bot_icons()
    labels = category_icon_labels() if categories_only else BOT_ICON_LABELS
    rows = [
        [{"text": f"{'✅' if key in icons else '▫️'} {label}",
          "callback_data": f"{BOT_ICON_PREFIX}choose:{key}"}]
        for key, label in labels.items()
    ]
    if categories_only:
        rows.append([{"text": "↩️ لوحة البوت", "callback_data": BOT_ICON_PREFIX + "open"}])
    else:
        rows.extend([
            [{"text": "🗂️ أيقونات الأقسام", "callback_data": BOT_ICON_PREFIX + "categories"}],
            [{"text": "▶️ معاينة الترحيب", "callback_data": BOT_ICON_PREFIX + "welcome"}],
        ])
    text = "🎛️ لوحة البوت\nاختر الزر اللي تبي تغيّر أيقونته."
    if not labels:
        text = "تعذّر جلب الأقسام الآن. جرّب مرة ثانية."
    telegram("sendMessage", chat_id=cid, text=text, reply_markup={"inline_keyboard": rows})


def handle_icon_callback(callback, cid, value):
    if cid != ADMIN_ID or callback.get("message", {}).get("chat", {}).get("type") != "private":
        telegram("answerCallbackQuery", callback_query_id=callback["id"], text="هذه اللوحة للمالك فقط.")
        return
    telegram("answerCallbackQuery", callback_query_id=callback["id"])
    action, _, key = value.removeprefix(BOT_ICON_PREFIX).partition(":")
    labels = category_icon_labels() if key.startswith("cat-") else BOT_ICON_LABELS
    label = labels.get(key)
    if action == "open":
        icon_panel(cid)
    elif action == "categories":
        icon_panel(cid, categories_only=True)
    elif action == "welcome":
        welcome(cid, animation=True)
    elif action == "choose" and label:
        telegram("sendMessage", chat_id=cid, text=f"إعداد أيقونة زر «{label}».",
                 reply_markup={"inline_keyboard": [
                     [{"text": "اختيار أيقونة", "callback_data": f"{BOT_ICON_PREFIX}set:{key}"}],
                     [{"text": "إرجاع الأيقونة الأصلية", "callback_data": f"{BOT_ICON_PREFIX}reset:{key}"}],
                 ]})
    elif action == "set" and label:
        telegram("sendMessage", chat_id=cid, text=icon_prompt(key, label),
                 reply_markup={"force_reply": True})
    elif action == "reset" and label:
        with db() as connection:
            connection.execute("DELETE FROM bot_state WHERE key=?", (BOT_ICON_PREFIX + key,))
        icon_panel(cid, categories_only=key.startswith("cat-"))
    elif key.startswith("cat-") and not label:
        telegram("sendMessage", chat_id=cid, text="القسم غير متاح الآن. افتح لوحة الأيقونات مرة ثانية.")


def icon_prompt(key, label):
    return BOT_ICON_PROMPT.format(label) + "\n[" + key + "]"


def handle_icon_reply(message, cid):
    reply = message.get("reply_to_message", {})
    sender = reply.get("from", {})
    if not sender.get("is_bot") or sender.get("username", "").lower() != BOT_USERNAME.lower():
        return False
    prompt = reply.get("text", "")
    if not prompt.startswith("أيقونة زر «"):
        return False
    key_hint = prompt.rsplit("\n", 1)[-1].strip("[]")
    labels = category_icon_labels() if key_hint.startswith("cat-") else BOT_ICON_LABELS
    for key, label in labels.items():
        if prompt not in (icon_prompt(key, label), BOT_ICON_PROMPT.format(label)):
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


def keyboard(cid, *, snapshot=None, custom_icons=True):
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
                button = row[0]
                button["text"] = button["text"].split(" ", 1)[1]
                button["icon_custom_emoji_id"] = icons[key]
    rows.insert(1, [one_button("💳 Payment & wallet" if english else "💳 الدفع والمحفظة", "pay")])
    if snapshot:
        rows = category_rows(snapshot, english) + rows
    else:
        rows.insert(0, [one_button("🗂️ Categories" if english else "🗂️ الأقسام", "home")])
    if cid == ADMIN_ID:
        rows.append([{"text": "🎛️ Bot settings" if english else "🎛️ لوحة البوت",
                      "callback_data": BOT_ICON_PREFIX + "open"}])
        rows.append([{"text": "⚙️ Store administration" if english else "⚙️ لوحة تحكم المتجر", "url": STORE_URL + "/admin"}])
    return {"inline_keyboard": rows}


def welcome(cid, *, animation=False):
    language, enabled = preference(cid)
    english = language == "en"
    text = (
        "👋 Welcome to Ramzoon!\nChoose a category in chat or open the Mini App.\n\n"
        + ("Notifications enabled." if enabled else "Notifications paused.")
        if english else
        "👋 يا هلا بك في رمزون!\nاختر القسم من الأزرار أو افتح الميني آب لتصفح المتجر.\n\n"
        + ("الإشعارات مفعّلة." if enabled else "الإشعارات متوقفة.")
    )
    rows = keyboard(cid, snapshot=live_catalog())["inline_keyboard"]
    if animation and welcome_video(cid, text, rows):
        return
    send_chat("sendMessage", cid, rows, text=text)


def process_update(update):
    callback = update.get("callback_query")
    if callback:
        cid = callback.get("from", {}).get("id")
        if not isinstance(cid, int) or cid <= 0:
            return
        value = callback.get("data", "")
        if value.startswith(BOT_ICON_PREFIX):
            handle_icon_callback(callback, cid, value)
            return
        if value.startswith(CATALOG_PREFIX):
            telegram("answerCallbackQuery", callback_query_id=callback["id"])
            if callback.get("message", {}).get("chat", {}).get("type") == "private":
                action, _, ref = value.removeprefix(CATALOG_PREFIX).partition(":")
                show_catalog(cid, action, ref)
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
    text = str(message.get("text", ""))
    command = text.split(maxsplit=1)[0].split("@")[0] if text else ""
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
    welcome(cid, animation=command == "/start")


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
    amount = "$" + format(data["price_cents"] / 100, ".2f")
    text = (
        f"📦 <b>New stock at Ramzoon</b>\n\n<b>{title}</b>\n➕ Added: {data['added']}\n"
        f"Available now: {data['stock']}\n💵 Price: {amount}"
        if english else
        f"📦 <b>دفعة جديدة في رمزون</b>\n\n<b>{title}</b>\n➕ تمت الإضافة: {data['added']}\n"
        f"الكمية المتوفرة حاليًا: {data['stock']}\n💵 السعر: {amount}"
    )
    return {
        "text": text,
        "parse_mode": "HTML",
        "reply_markup": {"inline_keyboard": [
            [{"text": "🛍️ Open product" if english else "🛍️ افتح المنتج", "style": "primary", "web_app": {"url": store_link(data["product_id"])}}],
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
        if self.path != "/stock-notifications":
            return self.respond(404, {"error": "not_found"})
        if not self.authenticated():
            return self.respond(401, {"error": "unauthorized"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self.respond(413, {"error": "invalid_length"})
            data = validate_event(json.loads(self.rfile.read(length)))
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
    restore_legacy_category_icons()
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
        {"command": "stop", "description": "إيقاف الإشعارات | Stop notifications"},
        {"command": "language", "description": "اللغة | Language"},
    ])
    telegram("setChatMenuButton", menu_button={
        "type": "web_app", "text": "🛍️ افتح متجر رمزون", "web_app": {"url": store_link()}
    })
    menu = telegram("getChatMenuButton")
    MINI_APP_READY = menu.get("type") == "web_app" and menu.get("web_app", {}).get("url") == store_link()
    if not MINI_APP_READY:
        raise RuntimeError("Telegram Mini App menu was not configured")
    server = ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "8080"))), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="notification-http").start()
    threading.Thread(target=delivery_loop, daemon=True, name="notification-delivery").start()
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
