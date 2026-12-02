"""Ramzoon storefront notifications with a durable, opt-out-aware delivery queue."""
import hmac
import hashlib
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
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple
import balance_checkout
import offer_campaigns
import telegram_product_admin


class OwnerProduct(NamedTuple):
    title: str
    price: str
    action: str
    category: str
    stock: int
    short_title: str = ""

DATA = Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "/data"))
DATABASE = DATA / "soqid-notifications.sqlite3"
STORE_URL = os.getenv("STOREFRONT_URL", "").rstrip("/")
ADMIN_ID = int(os.getenv("NOTIFICATIONS_ADMIN_ID", "8386371522"))
BOT_USERNAME = ""
MINI_APP_READY = False
PROFILE_READY = False
MAX_BODY = 16000
CHATGPT_CATEGORY = "ramzoon:chatgpt"
APPLE_PAY_PRODUCT = "gpt"
FOX_CATEGORIES = (
    ("chatgpt", "شات جي بي تي", "ChatGPT"),
    ("gemini", "Gemini", "Gemini"),
    ("canva", "Canva", "Canva"),
    ("capcut", "CapCut", "CapCut"),
    ("claude", "Claude", "Claude"),
    ("youtube", "YouTube", "YouTube"),
    ("microsoft", "Microsoft 365", "Microsoft 365"),
)
CATEGORY_PREFIX = "ramzoon:category:"
REFRESH_CATEGORY_PREFIX = "ramzoon:refresh-category:"
SHOW_PRODUCT = "ramzoon:applepay"
SHOW_TELEGRAM_APPLE_PAY = "ramzoon:applepay-29"
SHOW_CHATGPT_GO = "ramzoon:chatgpt-go-3m"
OWNER_PRODUCT_PREFIX = "ramzoon:product:"
CHATGPT_GO_TITLE = "GPT GO 3M (W49H)"
CHATGPT_GO_PRICE = "$2.50"
TELEGRAM_APPLE_PAY_TITLE = "ChatGPT Plus · Apple Pay"
TELEGRAM_APPLE_PAY_PRICE = "$5.49"
OWNER_PRODUCTS = {
    "apple": OwnerProduct(TELEGRAM_APPLE_PAY_TITLE, TELEGRAM_APPLE_PAY_PRICE, SHOW_TELEGRAM_APPLE_PAY, "chatgpt", 14),
    "go": OwnerProduct(CHATGPT_GO_TITLE, CHATGPT_GO_PRICE, SHOW_CHATGPT_GO, "chatgpt", 0),
    "canva-admin": OwnerProduct("Canva Edu Pro Admin Panel · 500 seats", "$4.99",
                                OWNER_PRODUCT_PREFIX + "canva-admin", "canva", 0, "Canva Admin · 500 seats"),
    "canva-1y": OwnerProduct("Canva Edu Pro 1Y", "$0.35", OWNER_PRODUCT_PREFIX + "canva-1y", "canva", 19),
    "canva-3y": OwnerProduct("Canva Edu Pro 3Y (like pro 99%)", "$1.99",
                             OWNER_PRODUCT_PREFIX + "canva-3y", "canva", 12, "Canva Edu Pro 3Y"),
}
OWNER_PREFIX = "owner:"
CONFIRM_ORDER = "ramzoon:order:"  # Older messages reopen the product instead of placing an order.
OWNER_PRODUCT_IDS = {
    "apple": "gpt", "go": "gpt-go", "canva-admin": "canva-edu-admin",
    "canva-1y": "canva-edu-1y", "canva-3y": "canva-edu-3y",
}
SUPPORT_URL = "https://t.me/m7mmd2030_1"
EXTERNAL_PAYMENT_PAGE = "https://ai-digital-payments.velvetyguppy1.chatgpt.site/"
EXTERNAL_PAYMENT_MENU = "ramzoon:external-payments"
COUPON_MENU = "ramzoon:coupon"
ORDER_GUIDE = "ramzoon:order-guide"
PAYMENT_DETAILS_PREFIX = "ramzoon:payment:"
RECEIPT_MENU = "ramzoon:receipts"
RECEIPT_PREFIX = "ramzoon:receipt:"
EXTERNAL_PAYMENT_METHODS = (
    ("pay-binance", "Binance Pay", "🟡"),
    ("pay-bybit", "Bybit", "🟠"),
    ("pay-bep", "USDT · BEP-20", "🟨"),
    ("pay-tron", "USDT · TRC-20", "🔺"),
    ("pay-ton", "USDT · TON", "💎"),
)
RECEIPT_METHODS = {key: name for key, name, _ in EXTERNAL_PAYMENT_METHODS}
PAYMENT_DETAILS = {
    "pay-binance": (("Binance Pay ID", "PAYMENT_BINANCE_PAY_ID"),),
    "pay-bybit": (("Bybit Pay ID", "PAYMENT_BYBIT_PAY_ID"),),
    "pay-bep": (("BEP-20", "PAYMENT_USDT_BEP20"),),
    "pay-tron": (("TRC-20", "PAYMENT_USDT_TRC20"),),
    "pay-ton": (("TON", "PAYMENT_USDT_TON"), ("Memo", "PAYMENT_USDT_TON_MEMO")),
}
PENDING_TOPUPS = (
    "FROM external_receipts r LEFT JOIN receipt_wallet_credits c ON c.receipt_id=r.id "
    "LEFT JOIN receipt_reviews v ON v.receipt_id=r.id "
    "WHERE (c.phase IS NULL OR c.phase!='credited') AND (v.outcome IS NULL OR v.outcome='approved')"
)
START_LABELS = ("🚀 ابدأ", "🚀 Start")
ACTIVITY_PAGE_SIZE = 8
NOTE_PAGE_SIZE = 9
NOTE_STATUSES = {
    "purchased": "تم الشراء",
    "sold": "تم البيع",
    "lost": "فُقد الحساب",
    "general": "ملاحظة عامة",
}
RIYADH_TIME = timezone(timedelta(hours=3))
CUSTOMER_BUTTONS = {
    EXTERNAL_PAYMENT_MENU: "فتح شحن الرصيد",
    RECEIPT_MENU: "فتح إرفاق إيصال التحويل",
    COUPON_MENU: "فتح كود خصم",
    ORDER_GUIDE: "فتح طريقة الطلب",
    "ramzoon:home": "رجع للقائمة الرئيسية",
    "notifications:language": "بدّل لغة البوت",
    "notifications:on": "فعّل الإشعارات",
    "notifications:off": "أوقف الإشعارات",
    "ads:stop": "أوقف الإشعارات",
}


class TelegramError(Exception):
    def __init__(self, code, retry_after=0, *, not_modified=False):
        super().__init__("Telegram request failed")
        self.code = code
        self.retry_after = retry_after
        self.not_modified = not_modified


def telegram(method, **params):
    if isinstance(params.get("photo"), Path):
        photo = params["photo"]
        boundary = "telegram-" + uuid.uuid4().hex
        parts = []
        for key, value in params.items():
            if key == "photo":
                continue
            parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
                          + (value if isinstance(value, str) else json.dumps(value)) + "\r\n").encode())
        parts.extend([
            (f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; '
             f'filename="{photo.name}"\r\nContent-Type: image/png\r\n\r\n').encode(),
            photo.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ])
        data = b"".join(parts)
        content_type = "multipart/form-data; boundary=" + boundary
    else:
        data = json.dumps(params).encode()
        content_type = "application/json"
    request = urllib.request.Request(
        "https://api.telegram.org/bot" + os.environ["BOT_TOKEN"] + "/" + method,
        data=data,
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
            not_modified=body.get("error_code") == 400 and "message is not modified" in body.get("description", "").lower(),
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


def admin_ids():
    configured = (
        int(value) for entry in os.getenv("TELEGRAM_CO_ADMIN_USER_IDS", "").split(",")
        if re.fullmatch(r"[1-9][0-9]{0,15}", value := entry.strip())
    )
    return (ADMIN_ID, *sorted({cid for cid in configured if cid < 2**52} - {ADMIN_ID}))


def setup():
    DATA.mkdir(parents=True, exist_ok=True)
    with db() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS customer_activity (
                id INTEGER PRIMARY KEY,
                event_key TEXT NOT NULL UNIQUE,
                cid INTEGER NOT NULL,
                username TEXT NOT NULL,
                action TEXT NOT NULL,
                detail TEXT NOT NULL,
                occurred_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS customer_activity_by_customer ON customer_activity(cid,id DESC);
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
            CREATE TABLE IF NOT EXISTS external_receipt_prompts (
                cid INTEGER PRIMARY KEY, method TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS external_receipts (
                id INTEGER PRIMARY KEY, cid INTEGER NOT NULL, message_id INTEGER NOT NULL,
                method TEXT NOT NULL, photo_id TEXT NOT NULL, received_at INTEGER NOT NULL,
                alert_status TEXT NOT NULL DEFAULT 'pending', retry_at INTEGER NOT NULL DEFAULT 0,
                UNIQUE(cid,message_id)
            );
            CREATE TABLE IF NOT EXISTS receipt_wallet_credits (
                receipt_id INTEGER PRIMARY KEY REFERENCES external_receipts(id),
                prompt_id INTEGER UNIQUE,
                cents INTEGER,
                phase TEXT NOT NULL CHECK(phase IN ('entering','ready','applying','credited'))
            );
        """)
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS admin_notes (
                id INTEGER PRIMARY KEY,
                status TEXT NOT NULL,
                title TEXT NOT NULL,
                details TEXT NOT NULL,
                created_by INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS admin_notes_by_status ON admin_notes(status,id DESC);
            CREATE TABLE IF NOT EXISTS admin_note_prompts (
                admin_id INTEGER PRIMARY KEY,
                message_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                note_id INTEGER REFERENCES admin_notes(id)
            );
            CREATE TABLE IF NOT EXISTS receipt_reviews (
                receipt_id INTEGER PRIMARY KEY REFERENCES external_receipts(id),
                admin_id INTEGER NOT NULL,
                outcome TEXT NOT NULL CHECK(outcome IN ('approved','rejected')),
                reviewed_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS receipt_admin_alerts (
                receipt_id INTEGER NOT NULL REFERENCES external_receipts(id),
                admin_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                retry_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(receipt_id,admin_id)
            );
            CREATE TABLE IF NOT EXISTS receipt_credit_prompts (
                admin_id INTEGER NOT NULL, prompt_id INTEGER NOT NULL,
                receipt_id INTEGER NOT NULL UNIQUE REFERENCES external_receipts(id),
                PRIMARY KEY(admin_id,prompt_id)
            );
        """)
        connection.execute(
            "INSERT OR IGNORE INTO receipt_reviews(receipt_id,admin_id,outcome,reviewed_at) "
            "SELECT receipt_id,?,'approved',? FROM receipt_wallet_credits", (ADMIN_ID,int(time.time())),
        )
        connection.execute(
            "INSERT OR IGNORE INTO receipt_admin_alerts(receipt_id,admin_id,status,retry_at) "
            "SELECT id,?,alert_status,retry_at FROM external_receipts", (ADMIN_ID,),
        )
        balance_checkout.setup(connection)
        offer_campaigns.setup(connection)
        # Replace previously configured IDs once without changing which labels
        # already omit a text emoji. Subsequent owner edits remain supported.
        if not connection.execute("SELECT 1 FROM bot_state WHERE key='button-icons:2026-12-01'").fetchone():
            connection.executemany(
                "UPDATE bot_state SET value=? WHERE key=?",
                [(icon_id, BOT_ICON_PREFIX + key) for key, icon_id in DEFAULT_BUTTON_ICONS.items()],
            )
            connection.execute("INSERT INTO bot_state VALUES ('button-icons:2026-12-01','1')")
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
    return (row["language"], bool(row["enabled"])) if row else ("en", False)


def subscribe(cid, enabled, language=None):
    current_language, _ = preference(cid)
    language = language if language in ("ar", "en") else current_language
    if not enabled:
        offer_campaigns.consent(sys.modules[__name__], cid, False)
    with db() as connection:
        connection.execute(
            "INSERT INTO subscribers(cid,language,enabled) VALUES (?,?,?) "
            "ON CONFLICT(cid) DO UPDATE SET language=excluded.language,enabled=excluded.enabled",
            (cid, language, int(enabled)),
        )


def store_link(product_id=None, **params):
    if product_id:
        params["product"] = product_id
    return STORE_URL + "/" + ("?" + urllib.parse.urlencode(params) if params else "")


SYSTEM_ICON_LABELS = {
    "dashboard": "لوحة التحكم",
    "store": "موقع الميني",
    "enable": "تفعيل الإشعارات",
    "disable": "إيقاف الإشعارات",
    "language": "اللغة",
    "order-guide": "طريقة الطلب",
    "coupon": "كود خصم",
    "orders": "طلباتي",
    "topup": "شحن الرصيد",
    "support": "الدعم",
    **{key: name for key, name, _ in EXTERNAL_PAYMENT_METHODS},
}
BOT_ICON_PREFIX = "bot-icons:"
ICON_PROMPT_PREFIX = "icon-prompt:"
BOT_ICON_PROMPT = "أيقونة زر «{}»\nرد على هذه الرسالة بإيموجي مخصص واحد من باقة تيليجرام."

# IDs supplied by the owner from MacOSiOSepack and AppLogosEmoji.
# Keep these as strings; button icons are independent of the button's text.
DEFAULT_BUTTON_ICONS = {
    "canva-1y": "5474432789417835465",
    "canva-3y": "5474329658663125395",
    "store": "5472182471367868489",
    "enable": "5474501216836794365",
    "disable": "5474622107281277759",
    "language": "5474509720872040883",
    "order-guide": "5474495332731600765",
    "coupon": "5472172090431913848",
    "orders": "5474272406749068028",
    "topup": "5474134881896250356",
    "support": "5474616145866667581",
    "pay-binance": "5224584208118217907",
    "pay-bybit": "5222030905895319476",
    "pay-bep": "5251589807129262518",
    "pay-tron": "5251399166415894427",
    "pay-ton": "5215297505276755176",
    "dashboard": "5474189599779603647",
}


def apply_button_icon(item, key, saved):
    icon_id = saved.get(key) or DEFAULT_BUTTON_ICONS.get(key)
    if icon_id:
        item["icon_custom_emoji_id"] = icon_id
    return item


def bot_icons():
    with db() as connection:
        return {
            row["key"].removeprefix(BOT_ICON_PREFIX): row["value"]
            for row in connection.execute("SELECT key,value FROM bot_state WHERE key LIKE 'bot-icons:%'")
        }


def icon_labels(language):
    return {
        **{key: f"قسم {category_title(key, ar, en, language, admin=True)}" for key, ar, en in FOX_CATEGORIES},
        **{key: product_title(key, language, admin=True) for key in OWNER_PRODUCTS},
        **SYSTEM_ICON_LABELS,
    }


def icon_panel(cid):
    language, _ = preference(cid)
    icons = bot_icons()
    rows = [
        [button(f"{'✅' if key in icons else '▫️'} {label}", callback_data=f"{BOT_ICON_PREFIX}choose:{key}")]
        for key, label in icon_labels(language).items()
    ]
    rows.append([button("↩️ لوحة التحكم", callback_data="admin")])
    send_menu(cid, "اختر الزر اللي تبي تغيّر أيقونته.", rows)


def handle_icon_callback(callback, cid, value):
    if not owner_callback_allowed(callback, cid):
        telegram("answerCallbackQuery", callback_query_id=callback["id"], text="هذه اللوحة للمالك فقط.")
        return
    telegram("answerCallbackQuery", callback_query_id=callback["id"])
    action, _, key = value.removeprefix(BOT_ICON_PREFIX).partition(":")
    if action == "open":
        return icon_panel(cid)
    language, _ = preference(cid)
    label = icon_labels(language).get(key)
    if label is None:
        return
    if action == "choose":
        send_menu(cid, f"إعداد أيقونة زر «{label}».", [
            [button("اختيار أيقونة", callback_data=f"{BOT_ICON_PREFIX}set:{key}")],
            [button("إرجاع الأيقونة الأصلية", callback_data=f"{BOT_ICON_PREFIX}reset:{key}")],
            [button("↩️ الأيقونات", callback_data=BOT_ICON_PREFIX + "open")],
        ])
    elif action == "set":
        prompt = telegram("sendMessage", chat_id=cid, text=BOT_ICON_PROMPT.format(label),
                          reply_markup={"force_reply": True})
        if isinstance(prompt, dict) and isinstance(prompt.get("message_id"), int):
            with db() as connection:
                connection.execute(
                    "INSERT INTO bot_state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (f"{ICON_PROMPT_PREFIX}{cid}:{key}", str(prompt["message_id"])),
                )
    elif action == "reset":
        with db() as connection:
            connection.execute("DELETE FROM bot_state WHERE key IN (?,?,?)",
                               (BOT_ICON_PREFIX + key, ICON_PROMPT_PREFIX + key, f"{ICON_PROMPT_PREFIX}{cid}:{key}"))
        icon_panel(cid)


def icon_reply_key(cid, reply):
    prefix = f"{ICON_PROMPT_PREFIX}{cid}:"
    with db() as connection:
        pending = connection.execute("SELECT key FROM bot_state WHERE key LIKE ? AND value=?",
                                     (prefix + "%", str(reply.get("message_id")))).fetchone()
        if pending:
            return pending["key"].removeprefix(prefix)
        if cid != ADMIN_ID:
            return None
        # The original owner's older prompts did not include a chat ID.
        legacy = connection.execute(
            "SELECT key FROM bot_state WHERE key LIKE ? AND key NOT LIKE ? AND value=?",
            (ICON_PROMPT_PREFIX + "%", ICON_PROMPT_PREFIX + "%:%", str(reply.get("message_id"))),
        ).fetchone()
        if legacy:
            return legacy["key"].removeprefix(ICON_PROMPT_PREFIX)
    # Recognize prompts sent by older releases before their message ID was saved.
    legacy_labels = {
        **{key: f"قسم {ar}" for key, ar, _ in FOX_CATEGORIES},
        **{key: product.title for key, product in OWNER_PRODUCTS.items()},
        **SYSTEM_ICON_LABELS,
    }
    return next((key for key, label in legacy_labels.items() if reply.get("text") == BOT_ICON_PROMPT.format(label)), None)


def handle_icon_reply(message, cid):
    reply = message.get("reply_to_message", {})
    sender = reply.get("from", {})
    if not BOT_USERNAME or not sender.get("is_bot") or sender.get("username", "").lower() != BOT_USERNAME.lower():
        return False
    key = icon_reply_key(cid, reply)
    if key is None:
        return False
    language, _ = preference(cid)
    label = icon_labels(language).get(key)
    if not label:
        return False
    ids = [entity["custom_emoji_id"] for entity in message.get("entities", [])
           if entity.get("type") == "custom_emoji" and entity.get("custom_emoji_id")]
    if len(ids) != 1:
        telegram("sendMessage", chat_id=cid, text="أرسل إيموجي مخصص واحد من باقة تيليجرام ردًا على رسالة الاختيار.")
        return True
    icon_id = ids[0]
    try:
        preview_button = button(label, icon_custom_emoji_id=icon_id, callback_data=BOT_ICON_PREFIX + "preview")
        preview = telegram("sendMessage", chat_id=cid, text="معاينة الأيقونة على الزر.",
                           reply_markup={"inline_keyboard": [[preview_button]]})
        buttons = preview.get("reply_markup", {}).get("inline_keyboard", []) if isinstance(preview, dict) else []
        accepted = any(item.get("icon_custom_emoji_id") == icon_id for row in buttons for item in row)
    except TelegramError as error:
        if error.code != 400:
            raise
        accepted = False
    if not accepted:
        telegram("sendMessage", chat_id=cid, text="تيليجرام ما قبل الأيقونة على الزر. جرّب إيموجي مخصص آخر وتأكد من أهلية البوت.")
        return True
    with db() as connection:
        connection.execute(
            "INSERT INTO bot_state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (BOT_ICON_PREFIX + key, icon_id),
        )
        connection.execute("DELETE FROM bot_state WHERE key=? AND value=?",
                           (f"{ICON_PROMPT_PREFIX}{cid}:{key}", str(reply.get("message_id"))))
        if cid == ADMIN_ID:
            connection.execute("DELETE FROM bot_state WHERE key=? AND value=?",
                               (ICON_PROMPT_PREFIX + key, str(reply.get("message_id"))))
    icon_panel(cid)
    return True


@lru_cache(maxsize=1)
def fox_default_icons():
    config = load_json(Path(__file__).with_name("catalog.json"), {})
    return {item["id"]: item["custom_emoji_id"] for item in config.get("products", [])
            if item.get("custom_emoji_id")}


def fox_icons():
    saved = fox_default_icons().copy()
    legacy_path = Path(os.getenv("STORE_STATE_PATH", str(DATA / "storefront.sqlite3"))).resolve()
    if legacy_path.is_file():
        try:
            with sqlite3.connect(legacy_path.as_uri() + "?mode=ro", uri=True) as legacy:
                saved.update((key, str(icon)) for key, icon in legacy.execute(
                    "SELECT pid,custom_emoji_id FROM category_icons"
                ) if str(icon).isdigit())
        except sqlite3.Error:
            pass
    return saved


def localized(language, arabic, english):
    return english if language == "en" else arabic


def button(text, **action):
    return {"text": text, **action}


def send_menu(cid, text, rows, **options):
    if os.getenv("DISABLE_MINI_APP", "0") == "1":
        rows = [[item for item in row if "web_app" not in item] for row in rows]
        rows = [row for row in rows if row]
    if not rows:
        return telegram("sendMessage", chat_id=cid, text=text, **options)
    try:
        telegram("sendMessage", chat_id=cid, text=text, reply_markup={"inline_keyboard": rows}, **options)
    except TelegramError as error:
        if error.code != 400 or not any("icon_custom_emoji_id" in item for row in rows for item in row):
            raise
        fallback = [[{key: value for key, value in item.items() if key != "icon_custom_emoji_id"}
                     for item in row] for row in rows]
        telegram("sendMessage", chat_id=cid, text=text, reply_markup={"inline_keyboard": fallback}, **options)


def owner_callback_allowed(callback, cid):
    chat = callback.get("message", {}).get("chat", {})
    return cid in admin_ids() and chat.get("type") == "private" and chat.get("id") == cid


def owner_setting(key, fallback=""):
    with db() as connection:
        row = connection.execute("SELECT value FROM bot_state WHERE key=?", (OWNER_PREFIX + key,)).fetchone()
    return row["value"] if row else fallback


def catalog_title(field, key, language, fallback, admin):
    name = owner_setting(f"{field}:{language}:{key}")
    if admin and not name:
        other_language = "ar" if language == "en" else "en"
        name = owner_setting(f"{field}:{other_language}:{key}")
    return name or fallback


def category_title(key, ar, en, language, *, admin=False):
    return catalog_title("title", key, language, localized(language, ar, en), admin)


def product_title(key, language, *, admin=False, shortened=False):
    product = OWNER_PRODUCTS[key]
    fallback = (product.short_title or product.title) if shortened else product.title
    return catalog_title("product-title", key, language, fallback, admin)


def owner_products_in(category):
    return [key for key, product in OWNER_PRODUCTS.items() if product.category == category]


def owner_stock(product):
    baseline = OWNER_PRODUCTS[product].stock
    return int(owner_setting(f"stock:{product}", str(baseline)))


def stock_line(language, quantity):
    if not quantity:
        return localized(language, "غير متوفر 🔴", "Out of stock 🔴")
    return localized(language, f"متوفر 🟢 · الكمية {quantity}", f"In stock 🟢 · Stock {quantity}")


def pending_topup_count(connection):
    return connection.execute("SELECT count(*) " + PENDING_TOPUPS).fetchone()[0]


def topup_requests_button():
    with db() as connection:
        count = pending_topup_count(connection)
    return button(f"💰 طلبات شحن الرصيد ({count})", callback_data="owner:topups",
                  **({"style": "primary"} if count else {}))


def owner_panel(cid):
    rows = [
        [button("إعلانات العروض", callback_data="owner:offers")],
        [topup_requests_button()],
        [button("📊 نشاط البوت", callback_data="owner:activity", style="primary"),
         button("🗒 الملاحظات", callback_data="owner:notes")],
        [button("📦 إضافة مخزون", callback_data="owner:inventory", style="success")],
        [button("➕ إضافة منتجات", callback_data=telegram_product_admin.ACTION, style="success")],
        [button("🗂 إدارة منتجات الأقسام", callback_data="owner:manage-products", style="success")],
        [button("📦 مخزون المنتجات", callback_data="owner:sections:stock", style="success")],
        [button("📝 تعديل الوصف", callback_data="owner:sections:desc"),
         button("📂 تعديل الأسماء", callback_data="owner:sections:title")],
        [button("🎨 الأيقونات", callback_data=BOT_ICON_PREFIX + "open"),
         button("🧾 الطلبات والتسليم", callback_data="owner:orders")],
        [button("↩️ القائمة الرئيسية", callback_data="ramzoon:home")],
    ]
    return send_menu(cid, "لوحة تحكم المالك", rows)


def owner_edit_prompt(setting, language, item):
    if setting == "stock" and item in OWNER_PRODUCTS:
        title = OWNER_PRODUCTS[item].title
        return f"مخزون «{title}»\nأرسل إجمالي الكمية المتوفرة للبيع. أرسل 0 إذا نفدت."
    language_label = localized(language, "العربية", "English")
    if setting == "desc" and item in OWNER_PRODUCTS:
        return f"وصف «{OWNER_PRODUCTS[item].title}» ({language_label})\nأرسل الوصف الجديد (حتى 500 حرف). أرسل /reset لمسح الوصف."
    if setting == "product-title" and item in OWNER_PRODUCTS:
        return f"اسم منتج «{OWNER_PRODUCTS[item].title}» ({language_label})\nأرسل الاسم الجديد (حتى 40 حرفًا). أرسل /reset لإرجاع الاسم الأصلي."
    if setting == "title":
        for key, ar, en in FOX_CATEGORIES:
            if key == item:
                return f"اسم قسم «{localized(language, ar, en)}» ({language_label})\nأرسل الاسم الجديد (حتى 32 حرفًا). أرسل /reset لإرجاع الاسم الأصلي."
    return None


def inventory_draft(cid):
    with db() as connection:
        row = connection.execute("SELECT value FROM bot_state WHERE key=?", (f"inventory-draft:{cid}",)).fetchone()
    return json.loads(row["value"]) if row else None


def save_inventory_draft(cid, draft):
    with db() as connection:
        key = f"inventory-draft:{cid}"
        if draft is None:
            connection.execute("DELETE FROM bot_state WHERE key=?", (key,))
        else:
            connection.execute(
                "INSERT INTO bot_state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(draft)),
            )


def inventory_buttons(draft):
    return [
        [button("✅ حفظ الحسابات", callback_data=f"owner:inventory-finish:{draft['id']}", style="success")],
        [button("إلغاء الدفعة", callback_data=f"owner:inventory-cancel:{draft['id']}")],
        [button("↩️ لوحة التحكم", callback_data="admin")],
    ]


def inventory_request(cid, draft, operation, **details):
    return store_request("/internal/inventory", {
        "admin_id": str(cid), "batch_id": draft["id"], "operation": operation, **details,
    })


def finish_inventory(cid, draft, operation):
    if operation == "finish" and (not draft.get("quantity") or draft.get("count", 0) != draft["quantity"]):
        return send_menu(cid, f"أكمل تحديد الكمية وبيانات الحسابات: {draft.get('count', 0)}/{draft.get('quantity', 0)}.", inventory_buttons(draft))
    status, result = inventory_request(cid, draft, operation)
    if status == 200:
        save_inventory_draft(cid, None)
        if operation == "finish":
            message = f"تم حفظ {result['batch_count']} حساب. إجمالي الحسابات المحفوظة لهذا المنتج: {result['product_count']}."
        else:
            message = "ألغيت الدفعة."
        return send_menu(cid, message, [[button("📦 إضافة مخزون", callback_data="owner:inventory")],
                                        [button("↩️ لوحة التحكم", callback_data="admin")]])
    if result.get("error") == "empty_batch":
        message = "أرسل الحسابات أولًا، ثم اضغط «حفظ الحسابات»."
    elif result.get("error") == "committed_batch" and operation == "cancel":
        save_inventory_draft(cid, None)
        return send_menu(cid, "الدفعة محفوظة بالفعل.", [[button("↩️ لوحة التحكم", callback_data="admin")]])
    else:
        message = "تعذر إتمام العملية. حاول مرة ثانية من نفس الأزرار."
    return send_menu(cid, message, inventory_buttons(draft))


def inventory_product_token(product_id):
    return hashlib.sha256(product_id.encode()).hexdigest()[:24]


def inventory_action(cid, page, args):
    draft = inventory_draft(cid)
    back = [button("↩️ لوحة التحكم", callback_data="admin")]
    if page in ("inventory-finish", "inventory-cancel"):
        if draft and args == [draft["id"]]:
            return finish_inventory(cid, draft, page.removeprefix("inventory-"))
        return send_menu(cid, "الدفعة انتهت أو تغيّرت. افتح «إضافة حسابات» من جديد.", [back])
    if draft and draft.get("open"):
        return send_menu(cid, "عندك دفعة مفتوحة. أرسل باقي الحسابات أو اضغط «حفظ الحسابات».", inventory_buttons(draft))
    status, catalog_data = store_request("/api/catalog")
    if status != 200:
        return send_menu(cid, "تعذر تحميل الأقسام الآن. أعد المحاولة.", [back])
    categories = catalog_data.get("categories", [])
    products = catalog_data.get("products", {})
    if page == "inventory" and not args:
        rows = [[button(category.get("ar") or category["name"], callback_data=f"owner:inventory-cat:{category['id']}")]
                for category in categories]
        return send_menu(cid, "اختر قسم المنتج.", rows + [back])
    if len(args) != 1:
        return
    if page == "inventory-cat":
        rows = [
            [button(product["name"][0][:64], callback_data="owner:inventory-pick:" + inventory_product_token(pid))]
            for pid, product in products.items() if product.get("category") == args[0]
        ]
        rows.append([button("↩️ الأقسام", callback_data="owner:inventory")])
        return send_menu(cid, "اختر المنتج." if len(rows) > 1 else "هذا القسم ما فيه منتجات حاليًا.", rows)
    if page != "inventory-pick":
        return
    pid = next((pid for pid in products if inventory_product_token(pid) == args[0]), None)
    if pid is None:
        return send_menu(cid, "المنتج غير متاح. افتح الأقسام من جديد.", [back])
    if draft is None:
        draft = {"id": str(uuid.uuid4()), "product_id": pid, "open": False}
        save_inventory_draft(cid, draft)
    if draft["product_id"] != pid:
        return send_menu(cid, "كمّل أو ألغِ الدفعة السابقة أولًا.", inventory_buttons(draft))
    status, result = inventory_request(cid, draft, "begin", product_id=pid)
    if status != 200:
        return send_menu(cid, "تعذر فتح الدفعة. أعد المحاولة أو ألغِ الدفعة.",
                         [[button("إعادة المحاولة", callback_data=f"owner:inventory-pick:{args[0]}")], *inventory_buttons(draft)[1:]])
    draft["open"] = True
    save_inventory_draft(cid, draft)
    return send_menu(cid, f"📦 {result.get('name', pid)}\nأرسل عدد الحسابات المراد إضافتها (1–100).", inventory_buttons(draft))


def handle_inventory_message(cid, text):
    draft = inventory_draft(cid)
    if not draft or not draft.get("open") or not text:
        return False
    if text in ("/done", "تم", "تمام", "أوكي", "اوكي"):
        finish_inventory(cid, draft, "finish")
        return True
    if text == "/cancel":
        finish_inventory(cid, draft, "cancel")
        return True
    if text.startswith("/"):
        return False
    if not draft.get("quantity"):
        if not text.strip().isdigit() or not 1 <= int(text.strip()) <= 100:
            send_menu(cid, "أرسل كمية صحيحة من 1 إلى 100.", inventory_buttons(draft))
            return True
        draft["quantity"] = int(text.strip())
        draft["count"] = 0
        save_inventory_draft(cid, draft)
        send_menu(cid, f"📦 الحساب 1 من {draft['quantity']}\nأرسل بيانات الحساب أو رابط التفعيل في رسالة واحدة.", inventory_buttons(draft))
        return True
    if draft.get("count", 0) >= draft["quantity"]:
        send_menu(cid, "اكتملت الكمية. اضغط حفظ الحسابات.", inventory_buttons(draft))
        return True
    units = [" | ".join(line.strip() for line in text.splitlines() if line.strip())]
    if not units or any(len(unit) > 2000 or re.search(r"[\x00-\x1f\x7f]", unit) for unit in units):
        send_menu(cid, "خلّ كل حساب في سطر بطول 2000 حرف أو أقل.", inventory_buttons(draft))
        return True
    added = 0
    for offset in range(0, len(units), 100):
        status, result = inventory_request(cid, draft, "append", units=units[offset:offset + 100])
        if status != 200:
            send_menu(cid, "تعذر حفظ الرسالة كاملة. تقدر تعيد إرسالها، والحسابات المكررة ما تُحسب.", inventory_buttons(draft))
            return True
        added += result["added"]
    draft["count"] = result["batch_count"]
    save_inventory_draft(cid, draft)
    if draft["count"] >= draft["quantity"]:
        prompt = "اكتملت الكمية. اضغط حفظ الحسابات."
    else:
        prompt = f"📦 الحساب {draft['count'] + 1} من {draft['quantity']}\nأرسل بيانات الحساب التالي."
    send_menu(cid, f"المخزون المدخل: {draft['count']}/{draft['quantity']}\n{prompt}", inventory_buttons(draft))
    return True


def show_note_list(cid, status="all", cursor=0):
    filters = [
        [button("الكل", callback_data="owner:notes:list:all"),
         button("تم الشراء", callback_data="owner:notes:list:purchased"),
         button("تم البيع", callback_data="owner:notes:list:sold")],
        [button("فُقد الحساب", callback_data="owner:notes:list:lost"),
         button("ملاحظات عامة", callback_data="owner:notes:list:general")],
    ]
    with db() as connection:
        notes = connection.execute(
            "SELECT id,status,title FROM admin_notes WHERE (?='all' OR status=?) "
            "AND (?=0 OR id<?) ORDER BY id DESC LIMIT ?", (status, status, cursor, cursor, NOTE_PAGE_SIZE+1),
        ).fetchall()
    rows = [[button("➕ إضافة ملاحظة", callback_data="owner:notes:new", style="success")], *filters]
    for note in notes[:NOTE_PAGE_SIZE]:
        rows.append([button(f"{NOTE_STATUSES[note['status']]} · {note['title'][:42]}",
                            callback_data=f"owner:notes:view:{note['id']}")])
    if len(notes) > NOTE_PAGE_SIZE:
        rows.append([button("الأقدم", callback_data=f"owner:notes:list:{status}:{notes[NOTE_PAGE_SIZE-1]['id']}")])
    rows.append([button("↩️ لوحة التحكم", callback_data="admin")])
    label = "كل الملاحظات" if status == "all" else NOTE_STATUSES[status]
    return send_menu(cid, f"🗒 {label}" + ("" if notes else "\nما فيه ملاحظات هنا إلى الآن."), rows)


def show_note(cid, note_id):
    with db() as connection:
        note = connection.execute("SELECT * FROM admin_notes WHERE id=?", (note_id,)).fetchone()
    back = [button("↩️ الملاحظات", callback_data="owner:notes")]
    if not note:
        return send_menu(cid, "الملاحظة غير موجودة.", [back])
    updated = datetime.fromtimestamp(note["updated_at"], RIYADH_TIME).strftime("%Y-%m-%d %H:%M")
    body = f"<b>{html.escape(note['title'])}</b>\n{NOTE_STATUSES[note['status']]}\nآخر تحديث: {updated}"
    if note["details"]:
        body += "\n\n" + html.escape(note["details"])
    return send_menu(cid, body, [
        [button("تعديل النص", callback_data=f"owner:notes:edit:{note_id}"),
         button("تغيير الحالة", callback_data=f"owner:notes:status:{note_id}")], back,
    ], parse_mode="HTML")


def note_prompt(cid, status, note_id=None):
    text = ("أرسل عنوان الملاحظة في أول سطر. إذا عندك تفاصيل، اكتبها في الأسطر اللي بعده. "
            "تقدر تلغي بالإرسال /cancel.")
    prompt = telegram("sendMessage", chat_id=cid, text=text, reply_markup={"force_reply": True})
    if isinstance(prompt, dict) and type(prompt.get("message_id")) is int:
        with db() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO admin_note_prompts(admin_id,message_id,status,note_id) VALUES (?,?,?,?)",
                (cid, prompt["message_id"], status, note_id),
            )


def owner_notes(cid, args):
    if not args:
        return show_note_list(cid)
    action, *values = args
    back = [button("↩️ الملاحظات", callback_data="owner:notes")]
    if action == "list" and len(values) in (1, 2) and (values[0] == "all" or values[0] in NOTE_STATUSES):
        if len(values) == 1 or re.fullmatch(r"[1-9][0-9]{0,15}", values[1]):
            return show_note_list(cid, values[0], int(values[1]) if len(values) == 2 else 0)
    if action == "new" and not values:
        options = [[button(label, callback_data=f"owner:notes:add:{status}")] for status, label in NOTE_STATUSES.items()]
        return send_menu(cid, "اختر حالة الملاحظة.", options + [back])
    if action == "add" and len(values) == 1 and values[0] in NOTE_STATUSES:
        return note_prompt(cid, values[0])
    if not values or not re.fullmatch(r"[1-9][0-9]{0,15}", values[0]):
        return
    note_id = int(values[0])
    if action == "view" and len(values) == 1:
        return show_note(cid, note_id)
    if action == "status" and len(values) == 1:
        options = [[button(label, callback_data=f"owner:notes:set:{note_id}:{status}")]
                   for status, label in NOTE_STATUSES.items()]
        return send_menu(cid, "اختر الحالة الجديدة.", options + [back])
    if action == "set" and len(values) == 2 and values[1] in NOTE_STATUSES:
        with db() as connection:
            connection.execute("UPDATE admin_notes SET status=?,updated_at=? WHERE id=?",
                               (values[1], int(time.time()), note_id))
        return show_note(cid, note_id)
    if action == "edit" and len(values) == 1:
        with db() as connection:
            note = connection.execute("SELECT status FROM admin_notes WHERE id=?", (note_id,)).fetchone()
        if note:
            return note_prompt(cid, note["status"], note_id)


def handle_note_reply(cid, message, text):
    if text == "/cancel":
        with db() as connection:
            removed = connection.execute("DELETE FROM admin_note_prompts WHERE admin_id=?", (cid,)).rowcount
        if removed:
            send_menu(cid, "ألغيت كتابة الملاحظة.", [[button("↩️ الملاحظات", callback_data="owner:notes")]])
        return bool(removed)
    reply = message.get("reply_to_message", {})
    sender = reply.get("from", {})
    if not BOT_USERNAME or not sender.get("is_bot") or sender.get("username", "").lower() != BOT_USERNAME.lower():
        return False
    title, _, details = text.partition("\n")
    title, details = title.strip(), details.strip()
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        prompt = connection.execute(
            "SELECT status,note_id FROM admin_note_prompts WHERE admin_id=? AND message_id=?",
            (cid, reply.get("message_id")),
        ).fetchone()
        if not prompt:
            return False
        if title and len(title) <= 75 and len(details) <= 3000:
            now = int(time.time())
            note_id = prompt["note_id"]
            if note_id:
                connection.execute("UPDATE admin_notes SET title=?,details=?,updated_at=? WHERE id=?",
                                   (title, details, now, note_id))
            else:
                note_id = connection.execute(
                    "INSERT INTO admin_notes(status,title,details,created_by,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                    (prompt["status"], title, details, cid, now, now),
                ).lastrowid
            connection.execute("DELETE FROM admin_note_prompts WHERE admin_id=?", (cid,))
        else:
            note_id = None
    if note_id:
        show_note(cid, note_id)
    else:
        send_menu(cid, "اكتب عنوانًا حتى 75 حرفًا، والتفاصيل حتى 3000 حرف، ثم رد على الرسالة الأصلية.", [])
    return True


def owner_catalog_action(cid, value):
    actions = value.removeprefix(OWNER_PREFIX).split(":")
    page = actions[0]
    if page == "offers":
        return offer_campaigns.action(sys.modules[__name__], cid, actions[1:])
    back = [button("↩️ لوحة التحكم", callback_data="admin")]
    if page == "activity":
        return owner_activity(cid, actions[1:])
    if page == "notes":
        return owner_notes(cid, actions[1:])
    if page == "inventory" or page.startswith("inventory-"):
        return inventory_action(cid, page, actions[1:])
    if page == "add-product":
        return telegram_product_admin.action(sys.modules[__name__], cid, actions[1:])
    if page == "manage-products":
        if len(actions) == 1:
            language, _ = preference(cid)
            rows = [[button(category_title(key, ar, en, language, admin=True),
                            callback_data="owner:manage-products:" + key)]
                    for key, ar, en in FOX_CATEGORIES]
            return send_menu(cid, "اختر القسم.", rows + [back])
        key = actions[1]
        if not any(key == category[0] for category in FOX_CATEGORIES):
            return
        return send_menu(cid, "إدارة القسم: " + key + "\nاختر إدارة المنتجات أو التصنيفات من لوحة المتجر.",
                         [[button("➕ إضافة منتج للقسم", callback_data=telegram_product_admin.ACTION + ":category:" + ("gpt" if key == "chatgpt" else key), style="success")],
                          [button("إدارة المنتجات والتصنيفات", web_app={"url": STORE_URL + "/admin"}, style="success")],
                          [button("↩️ الأقسام", callback_data="owner:manage-products")], back])
    if page == "orders":
        send_menu(cid, "يظهر الطلب «مدفوع» بعد الخصم من الرصيد، ويصبح «تم التسليم» بعد إرسال بيانات المنتج للعميل.", [
            [button("صور التحويلات", callback_data="owner:receipts")],
            [button("إدارة طلبات الميني آب", web_app={"url": STORE_URL + "/admin"})], back,
        ])
        return
    if page == "topups":
        owner_topups(cid, actions[1:])
        return
    if page == "receipts":
        owner_receipts(cid, actions[1:])
        return
    if page in ("receipt-approve", "receipt-reject"):
        return review_receipt(cid, actions[1:], page == "receipt-approve")
    if page in ("credit", "credit-edit", "credit-confirm"):
        owner_wallet_credit(cid, page, actions[1:])
        return
    if page == "sections" and len(actions) == 2 and actions[1] in ("stock", "desc", "title"):
        setting = actions[1]
        language, _ = preference(cid)
        rows = [[button(category_title(key, ar, en, language, admin=True), callback_data=f"owner:category:{setting}:{key}")]
                for key, ar, en in FOX_CATEGORIES]
        send_menu(cid, "اختر القسم.", rows + [back])
        return
    if page == "category" and len(actions) == 3:
        _, setting, key = actions
        if not any(key == category[0] for category in FOX_CATEGORIES):
            return
        back = [button("↩️ الأقسام", callback_data=f"owner:sections:{setting}")]
        products = owner_products_in(key)
        if setting == "title":
            rows = owner_language_rows(setting, key)
            if products:
                rows.append([button("أسماء المنتجات", callback_data=f"owner:category:product-title:{key}")])
        elif setting in ("stock", "desc", "product-title"):
            if not products:
                send_menu(cid, "ما فيه منتجات في هذا القسم تُدار من داخل البوت حاليًا.", [back])
                return
            rows = []
            language, _ = preference(cid)
            for product in products:
                title = product_title(product, language, admin=True)
                if setting == "stock":
                    action = f"owner:edit:stock:ar:{product}"
                    title = f"{title} · {owner_stock(product)}"
                else:
                    action = f"owner:{setting}:{product}"
                rows.append([button(title, callback_data=action)])
        else:
            return
        send_menu(cid, "اختر اللغة." if setting == "title" else "اختر المنتج.", rows + [back])
        return
    if page in ("desc", "product-title") and len(actions) == 2 and actions[1] in OWNER_PRODUCTS:
        rows = owner_language_rows(page, actions[1])
        category = OWNER_PRODUCTS[actions[1]].category
        rows.append([button("↩️ المنتجات", callback_data=f"owner:category:{page}:{category}")])
        send_menu(cid, "اختر لغة الوصف." if page == "desc" else "اختر لغة الاسم.", rows)
        return
    if page == "edit" and len(actions) == 4 and actions[2] in ("ar", "en"):
        prompt = owner_edit_prompt(*actions[1:])
        if prompt:
            telegram("sendMessage", chat_id=cid, text=prompt, reply_markup={"force_reply": True})


def owner_language_rows(setting, item):
    return [[button("العربية", callback_data=f"owner:edit:{setting}:ar:{item}"),
             button("English", callback_data=f"owner:edit:{setting}:en:{item}")]]


def handle_owner_edit_reply(cid, message, text):
    reply = message.get("reply_to_message", {})
    sender = reply.get("from", {})
    if not BOT_USERNAME or not sender.get("is_bot") or sender.get("username", "").lower() != BOT_USERNAME.lower():
        return False
    prompts = {
        owner_edit_prompt("stock", "ar", product): (f"stock:{product}", "stock")
        for product in OWNER_PRODUCTS
    }
    for language in ("ar", "en"):
        for product in OWNER_PRODUCTS:
            prompts[owner_edit_prompt("desc", language, product)] = (f"desc:{language}:{product}", "desc")
            prompts[owner_edit_prompt("product-title", language, product)] = (f"product-title:{language}:{product}", "product-title")
        for category, _, _ in FOX_CATEGORIES:
            prompts[owner_edit_prompt("title", language, category)] = (f"title:{language}:{category}", "title")
    if reply.get("text") not in prompts:
        return False
    key, setting = prompts[reply["text"]]
    limit = {"title": 32, "product-title": 40}.get(setting, 500)
    reset = setting != "stock" and text == "/reset"
    if setting == "stock":
        valid = text.isdecimal() and len(text) <= 7 and int(text) <= 1000000
        if valid:
            text = str(int(text))
    else:
        valid = bool(text) and len(text) <= limit and (setting == "desc" or "\n" not in text)
    if not valid:
        send_menu(cid, "الإدخال غير صالح. رد على رسالة الطلب الأصلية بالقيمة الصحيحة.", [])
        return True
    if setting == "stock":
        status, _ = store_request("/internal/inventory", {
            "operation": "set_stock", "admin_id": str(cid),
            "product_id": OWNER_PRODUCT_IDS[key.split(":", 1)[1]], "stock": int(text),
        })
        if status != 200:
            send_menu(cid, "تعذر حفظ الكمية في المتجر. رد على الرسالة الأصلية للمحاولة مرة ثانية.", [])
            return True
    with db() as connection:
        if reset:
            connection.execute("DELETE FROM bot_state WHERE key=?", (OWNER_PREFIX + key,))
        else:
            connection.execute(
                "INSERT INTO bot_state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (OWNER_PREFIX + key, text),
            )
    confirmation = f"تم حفظ المخزون المعروض: {text}." if setting == "stock" else "تم حفظ التعديل."
    send_menu(cid, confirmation, [[button("↩️ لوحة التحكم", callback_data="admin")]])
    return True


def external_payments_menu(cid, language):
    icons = bot_icons()
    rows = []
    for key, name, fallback in EXTERNAL_PAYMENT_METHODS:
        item = button(name if key in icons else f"{fallback} {name}", callback_data=PAYMENT_DETAILS_PREFIX + key)
        apply_button_icon(item, key, icons)
        rows.append([item])
    rows.extend([
        [button("👤 @SAAI2030", url="https://t.me/SAAI2030"), button("👤 @SAAID2030", url="https://t.me/SAAID2030")],
        [button(localized(language, "📎 إرفاق صورة التحويل", "📎 Attach transfer receipt"), callback_data=RECEIPT_MENU)],
        [button(localized(language, "↩️ رجوع", "↩️ Back"), callback_data="ramzoon:home")],
    ])
    text = localized(
        language,
        "طرق شحن الرصيد\nتواصل مع الإدارة أو اختر طريقة التحويل، ثم أرسل الإيصال لإضافة الرصيد يدويًا.",
        "Balance top-up\nContact an admin or choose a payment method, then submit your receipt for manual credit.",
    )
    return send_menu(cid, text, rows)


def payment_details(cid, language, method):
    details = [(label, os.getenv(key, "").strip()) for label, key in PAYMENT_DETAILS[method]]
    # The address or Pay ID is required. A TON memo is shown separately when configured.
    has_details = bool(details[0][1]) and all(len(value) <= 256 for _, value in details)
    rows = []
    lines = [f"<b>{html.escape(RECEIPT_METHODS[method])}</b>"]
    if has_details:
        for label, value in details:
            if not value:
                continue
            lines.extend([f"<b>{label}</b>", f"<pre>{html.escape(value)}</pre>"])
            rows.append([button(localized(language, f"📋 نسخ {label}", f"📋 Copy {label}"),
                                copy_text={"text": value}, style="primary")])
    else:
        rows.append([button(localized(language, "عرض بيانات التحويل", "View payment details"),
                            url=f"{EXTERNAL_PAYMENT_PAGE}#{method}")])
    with db() as connection:
        connection.execute(
            "INSERT INTO external_receipt_prompts(cid,method) VALUES (?,?) "
            "ON CONFLICT(cid) DO UPDATE SET method=excluded.method", (cid, method),
        )
    lines.append(localized(language, "بعد التحويل، أرسل صورة الإيصال هنا في المحادثة للمراجعة.",
                           "After transferring, send a photo of the receipt in this chat for review."))
    rows.extend([
        [button(localized(language, "📎 إرسال صورة التحويل", "📎 Send transfer receipt"),
                callback_data=RECEIPT_PREFIX + method)],
        [button(localized(language, "↩️ طرق الدفع", "↩️ Payment methods"), callback_data=EXTERNAL_PAYMENT_MENU)],
    ])
    return send_menu(cid, "\n".join(lines), rows, parse_mode="HTML")


def receipt_menu(cid, language):
    rows = [[button(name, callback_data=RECEIPT_PREFIX + key)] for key, name in RECEIPT_METHODS.items()]
    rows.append([button(localized(language, "↩️ رجوع", "↩️ Back"), callback_data=EXTERNAL_PAYMENT_MENU)])
    return send_menu(cid, localized(language, "اختر طريقة التحويل اللي استخدمتها.", "Which payment method did you use?"), rows)


def prompt_receipt(cid, language, method):
    name = RECEIPT_METHODS[method]
    with db() as connection:
        connection.execute(
            "INSERT INTO external_receipt_prompts(cid,method) VALUES (?,?) "
            "ON CONFLICT(cid) DO UPDATE SET method=excluded.method", (cid, method),
        )
    text = localized(
        language,
        f"{name}\nأرفق صورة التحويل هنا للمراجعة. للإلغاء أرسل /cancel.",
        f"{name}\nAttach a photo of the transfer here for review. Send /cancel to cancel.",
    )
    return telegram("sendMessage", chat_id=cid, text=text, reply_markup={"force_reply": True})


def cancel_receipt_prompt(cid):
    with db() as connection:
        return connection.execute("DELETE FROM external_receipt_prompts WHERE cid=?", (cid,)).rowcount > 0


def handle_external_receipt(cid, message):
    message_id = message.get("message_id")
    if message.get("from", {}).get("id") != cid or type(message_id) is not int:
        return False
    photos = message.get("photo") or []
    photo_id = photos[-1].get("file_id") if photos else None
    with db() as connection:
        if photo_id:
            connection.execute("BEGIN IMMEDIATE")
        receipt = connection.execute(
            "SELECT id FROM external_receipts WHERE cid=? AND message_id=?", (cid, message_id),
        ).fetchone()
        if not receipt:
            prompt = connection.execute("SELECT method FROM external_receipt_prompts WHERE cid=?", (cid,)).fetchone()
            if not prompt:
                return False
            if photo_id:
                receipt_id = connection.execute(
                    "INSERT INTO external_receipts(cid,message_id,method,photo_id,received_at) VALUES (?,?,?,?,?)",
                    (cid, message_id, prompt["method"], photo_id, int(time.time())),
                ).lastrowid
                connection.executemany(
                    "INSERT INTO receipt_admin_alerts(receipt_id,admin_id) VALUES (?,?)",
                    ((receipt_id, admin_id) for admin_id in admin_ids()),
                )
                record_customer_activity(connection, f"receipt:{receipt_id}", message["from"],
                                         "أرسل إيصال تحويل", RECEIPT_METHODS.get(prompt["method"], ""),
                                         message.get("date"))
                connection.execute("DELETE FROM external_receipt_prompts WHERE cid=?", (cid,))
        else:
            receipt_id = receipt["id"]
    language, _ = preference(cid)
    if not photo_id:
        text = localized(language, "أرسل صورة التحويل فقط، أو /cancel للإلغاء.", "Send a photo of the transfer, or /cancel to cancel.")
    else:
        text = localized(language,
                         f"تم استلام صورة التحويل #{receipt_id}. بانتظار مراجعة الإدارة.",
                         f"Transfer receipt #{receipt_id} received. Awaiting review.")
    telegram("sendMessage", chat_id=cid, text=text)
    return True


def send_receipt_photo(cid, receipt):
    method = RECEIPT_METHODS.get(receipt["method"], receipt["method"])
    caption = (f"🧾 طلب شحن رصيد #{receipt['id']}\n{method}\n"
               f"معرّف العميل: {receipt['cid']}")
    with db() as connection:
        record = connection.execute(
            "SELECT v.outcome,c.phase,c.cents FROM external_receipts r "
            "LEFT JOIN receipt_reviews v ON v.receipt_id=r.id "
            "LEFT JOIN receipt_wallet_credits c ON c.receipt_id=r.id WHERE r.id=?", (receipt["id"],),
        ).fetchone()
    rows = []
    rid = receipt["id"]
    if record["phase"] == "credited":
        caption += f"\nتمت إضافة {usd_amount(record['cents'])} للمحفظة."
    elif record["outcome"] == "rejected":
        caption += "\nتم رفض الإيصال."
    elif record["outcome"] == "approved":
        caption += "\nتم قبول الإيصال. بانتظار إضافة الرصيد يدويًا."
        rows.append([button("➕ إضافة رصيد يدويًا", callback_data=f"owner:credit:{rid}", style="success")])
    else:
        caption += "\nبانتظار مراجعة الإيصال."
        rows.append([
            button("✅ قبول", callback_data=f"owner:receipt-approve:{rid}", style="success"),
            button("❌ رفض", callback_data=f"owner:receipt-reject:{rid}", style="danger"),
        ])
    rows.append([topup_requests_button()])
    telegram("sendPhoto", chat_id=cid, photo=receipt["photo_id"], caption=caption, protect_content=True,
             reply_markup={"inline_keyboard": rows} if rows else None)


def review_receipt(cid, args, approved):
    if len(args) != 1 or not re.fullmatch(r"[1-9][0-9]{0,17}", args[0]):
        return
    receipt_id = int(args[0])
    outcome = "approved" if approved else "rejected"
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        receipt = connection.execute("SELECT * FROM external_receipts WHERE id=?", (receipt_id,)).fetchone()
        if not receipt:
            return
        inserted = connection.execute(
            "INSERT OR IGNORE INTO receipt_reviews(receipt_id,admin_id,outcome,reviewed_at) VALUES (?,?,?,?)",
            (receipt_id, cid, outcome, int(time.time())),
        ).rowcount
    if inserted:
        language, _ = preference(receipt["cid"])
        if approved:
            text = localized(language, f"قُبل إيصال الشحن #{receipt_id}. بانتظار إضافة الرصيد من الإدارة.",
                             f"Top-up receipt #{receipt_id} was approved. Your balance will be added by an admin.")
        else:
            text = localized(language, f"رُفض إيصال الشحن #{receipt_id}. تواصل مع الدعم للاستفسار.",
                             f"Top-up receipt #{receipt_id} was declined. Contact support if you have questions.")
        try:
            telegram("sendMessage", chat_id=receipt["cid"], text=text)
        except TelegramError as error:
            print("Receipt review notification unavailable:", error.code, flush=True)
    return send_receipt_photo(cid, receipt)


def owner_topups(cid, args):
    if len(args) > 1 or (args and not re.fullmatch(r"[1-9][0-9]{0,17}", args[0])):
        return
    with db() as connection:
        count = pending_topup_count(connection)
        page_filter = " AND r.id<?" if args else ""
        receipts = connection.execute(
            "SELECT r.id,r.method " + PENDING_TOPUPS + page_filter + " ORDER BY r.id DESC LIMIT 11",
            (int(args[0]),) if args else (),
        ).fetchall()
    rows = [[button(f"#{row['id']} · {RECEIPT_METHODS.get(row['method'], row['method'])}",
                    callback_data=f"owner:receipts:{row['id']}")] for row in receipts[:10]]
    if len(receipts) > 10:
        rows.append([button("الطلبات الأقدم", callback_data=f"owner:topups:{receipts[9]['id']}")])
    rows.append([button("↻ تحديث الطلبات", callback_data="owner:topups"),
                 button("↩️ لوحة التحكم", callback_data="admin")])
    title = f"طلبات شحن الرصيد بانتظار المراجعة: {count}" if count else "ما فيه طلبات شحن رصيد معلّقة."
    return send_menu(cid, title, rows)


def owner_receipts(cid, args):
    if not args:
        with db() as connection:
            receipts = connection.execute(
                "SELECT id,method FROM external_receipts ORDER BY id DESC LIMIT 10"
            ).fetchall()
        rows = [[button(f"#{row['id']} · {RECEIPT_METHODS.get(row['method'], row['method'])}",
                        callback_data=f"owner:receipts:{row['id']}")] for row in receipts]
        rows.append([button("↩️ الطلبات والتسليم", callback_data="owner:orders")])
        return send_menu(cid, "آخر صور التحويلات" if receipts else "ما وصلتك صور تحويل حتى الآن.", rows)
    if len(args) == 1 and args[0].isascii() and args[0].isdigit() and len(args[0]) <= 18:
        with db() as connection:
            receipt = connection.execute("SELECT * FROM external_receipts WHERE id=?", (int(args[0]),)).fetchone()
        if receipt:
            send_receipt_photo(cid, receipt)


def usd_amount(cents):
    return f"${cents // 100}.{cents % 100:02d}"


def wallet_credit_confirmation(cid, receipt_id, customer_id, cents, retry=False):
    text = f"إيصال #{receipt_id}\nالعميل: {customer_id}\nالمبلغ: {usd_amount(cents)}"
    if retry:
        text += "\nلم يتأكد حفظ الإضافة. أعد المحاولة بنفس المبلغ."
    rows = [
        [button("تأكيد إضافة الرصيد" if not retry else "إعادة محاولة الإضافة",
                callback_data=f"owner:credit-confirm:{receipt_id}:{cents}", style="success")],
    ]
    if not retry:
        rows.append([button("تعديل المبلغ", callback_data=f"owner:credit-edit:{receipt_id}")])
    rows.append([button("↩️ العودة للإيصال", callback_data=f"owner:receipts:{receipt_id}")])
    return send_menu(cid, text, rows)


def owner_wallet_credit(cid, action, args):
    expected_arguments = 2 if action == "credit-confirm" else 1
    if len(args) != expected_arguments or any(not re.fullmatch(r"[1-9][0-9]{0,17}", arg) for arg in args):
        return
    receipt_id = int(args[0])
    with db() as connection:
        receipt = connection.execute(
            "SELECT r.cid, c.phase, c.cents, v.outcome FROM external_receipts r "
            "LEFT JOIN receipt_wallet_credits c ON r.id=c.receipt_id "
            "LEFT JOIN receipt_reviews v ON r.id=v.receipt_id WHERE r.id=?", (receipt_id,),
        ).fetchone()
    if not receipt:
        return
    if receipt["outcome"] != "approved":
        return owner_receipts(cid, [str(receipt_id)])
    if receipt["phase"] == "credited":
        return send_menu(cid, f"تمت إضافة {usd_amount(receipt['cents'])} للإيصال #{receipt_id} سابقًا.", [])
    if action != "credit-confirm":
        if receipt["phase"] == "applying":
            return wallet_credit_confirmation(cid, receipt_id, receipt["cid"], receipt["cents"], retry=True)
        if action == "credit" and receipt["phase"] == "ready":
            return wallet_credit_confirmation(cid, receipt_id, receipt["cid"], receipt["cents"])
        prompt = telegram("sendMessage", chat_id=cid,
                          text=f"رد على هذه الرسالة بالمبلغ بالدولار للإيصال #{receipt_id}. مثال: 6.50",
                          reply_markup={"force_reply": True})
        if isinstance(prompt, dict) and type(prompt.get("message_id")) is int:
            with db() as connection:
                changed = connection.execute(
                    "INSERT INTO receipt_wallet_credits(receipt_id,phase) VALUES (?,'entering') "
                    "ON CONFLICT(receipt_id) DO UPDATE SET prompt_id=NULL, cents=NULL, phase='entering' "
                    "WHERE receipt_wallet_credits.phase IN ('entering','ready')", (receipt_id,),
                ).rowcount
                if changed:
                    connection.execute("DELETE FROM receipt_credit_prompts WHERE receipt_id=?", (receipt_id,))
                    connection.execute(
                        "INSERT INTO receipt_credit_prompts(admin_id,prompt_id,receipt_id) VALUES (?,?,?)",
                        (cid, prompt["message_id"], receipt_id),
                    )
        return
    cents = int(args[1])
    with db() as connection:
        changed = connection.execute(
            "UPDATE receipt_wallet_credits SET phase='applying' "
            "WHERE receipt_id=? AND cents=? AND phase IN ('ready','applying')", (receipt_id, cents),
        ).rowcount
    if not changed:
        return
    status, result = store_request("/internal/wallet/credit", {
        "receipt_id": str(receipt_id), "telegram_id": str(receipt["cid"]), "cents": cents,
    })
    if status != 200:
        return wallet_credit_confirmation(cid, receipt_id, receipt["cid"], cents, retry=True)
    if type(result.get("balance_cents")) is not int or result.get("receipt_id") != str(receipt_id) or result.get("cents") != cents:
        return wallet_credit_confirmation(cid, receipt_id, receipt["cid"], cents, retry=True)
    with db() as connection:
        connection.execute("UPDATE receipt_wallet_credits SET phase='credited' WHERE receipt_id=? AND cents=?",
                           (receipt_id, cents))
        balance_checkout.queue_topup(connection, receipt_id, receipt["cid"], result["balance_cents"])
    balance_checkout.send_topup_alert(sys.modules[__name__], receipt_id)
    text = f"تمت إضافة {usd_amount(cents)} لمحفظة العميل. الرصيد الآن {usd_amount(result['balance_cents'])}."
    return send_menu(cid, text, [[topup_requests_button()]])


def handle_wallet_credit_reply(cid, message, text):
    reply = message.get("reply_to_message", {})
    sender = reply.get("from", {})
    if not BOT_USERNAME or not sender.get("is_bot") or sender.get("username", "").lower() != BOT_USERNAME.lower():
        return False
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT c.receipt_id,r.cid FROM receipt_wallet_credits c JOIN external_receipts r ON c.receipt_id=r.id "
            "LEFT JOIN receipt_credit_prompts p ON p.receipt_id=c.receipt_id WHERE c.phase='entering' "
            "AND ((p.admin_id=? AND p.prompt_id=?) OR (p.admin_id IS NULL AND ? AND c.prompt_id=?))",
            (cid, reply.get("message_id"), cid == ADMIN_ID, reply.get("message_id")),
        ).fetchone()
        if not row:
            return False
        number = re.fullmatch(r"(\d{1,6})(?:[.٫](\d{1,2}))?", text)
        cents = int(number[1]) * 100 + int((number[2] or "").ljust(2, "0")) if number else 0
        if 1 <= cents <= 10_000_000:
            updated = connection.execute(
                "UPDATE receipt_wallet_credits SET cents=?,phase='ready' WHERE receipt_id=? AND phase='entering'",
                (cents, row["receipt_id"]),
            ).rowcount
        else:
            updated = False
    if updated:
        wallet_credit_confirmation(cid, row["receipt_id"], row["cid"], cents)
    elif not 1 <= cents <= 10_000_000:
        send_menu(cid, "رد على رسالة المبلغ الأصلية برقم أكبر من صفر وبمنزلتين عشريتين كحد أقصى.", [])
    return True


def keyboard(cid):
    language, enabled = preference(cid)
    english = language == "en"
    icons = fox_icons()
    overrides = bot_icons()
    categories = []
    for key, ar, en in FOX_CATEGORIES:
        item = button(category_title(key, ar, en, language),
                      callback_data=CHATGPT_CATEGORY if key == "chatgpt" else CATEGORY_PREFIX + key)
        if key == "youtube":
            item["style"] = "danger"
        icon = overrides.get(key)
        if icon or icons.get(key):
            item["icon_custom_emoji_id"] = icon or icons[key]
        categories.append(item)
    rows = [categories[index:index + 3] for index in range(0, len(categories), 3)]
    store = button(localized(language, "موقع الميني", "Mini App"),
                   web_app={"url": store_link()}, style="success")
    notification = button(
        localized(language, "🔕 إيقاف الإشعارات", "🔕 Stop notifications") if enabled else
        localized(language, "🔔 تفعيل الإشعارات", "🔔 Enable notifications"),
        callback_data="notifications:off" if enabled else "notifications:on")
    language_button = button("🌐 العربية" if english else "🌐 English", callback_data="notifications:language")
    for item, key in ((notification, "disable" if enabled else "enable"), (language_button, "language")):
        if key in overrides:
            item["text"] = item["text"].split(" ", 1)[1]
            item["icon_custom_emoji_id"] = overrides[key]
    coupon = button(localized(language, "كود خصم", "Discount code"),
                    callback_data=COUPON_MENU, style="danger")
    order_guide = button(localized(language, "طريقة الطلب", "How to order"), callback_data=ORDER_GUIDE)
    orders = button(localized(language, "طلباتي", "My orders"), callback_data="ramzoon:my-orders", style="primary")
    topup = button(localized(language, "شحن الرصيد", "Top up"),
                   callback_data=EXTERNAL_PAYMENT_MENU, style="success")
    support = button(localized(language, "الدعم", "Support"), url=SUPPORT_URL)
    for item, key in ((coupon, "coupon"), (orders, "orders"), (topup, "topup"), (support, "support"),
                      (order_guide, "order-guide"), (store, "store")):
        apply_button_icon(item, key, overrides)
    rows.extend([
        [coupon, orders],
        [topup, support],
        [order_guide],
        [language_button],
        [store],
        [notification],
    ])
    if cid in admin_ids():
        rows.append([apply_button_icon(button("لوحة التحكم", callback_data="admin", style="danger"),
                                       "dashboard", overrides)])
    apply_button_icon(notification, "disable" if enabled else "enable", overrides)
    apply_button_icon(language_button, "language", overrides)
    if os.getenv("DISABLE_MINI_APP", "0") == "1":
        rows = [[item for item in row if "web_app" not in item] for row in rows]
        rows = [row for row in rows if row]
    return {"inline_keyboard": rows}


WELCOME_NAMES = {}

def welcome(cid, *, include_greeting=True):
    language, _ = preference(cid)
    name = WELCOME_NAMES.get(cid, "")
    greeting = localized(language, f"👋 أهلًا وسهلًا بك، {name}!" if name else "👋 أهلًا وسهلًا بك!", f"👋 Welcome, {name}!" if name else "👋 Welcome!")
    text = greeting + "\n\n" + localized(language,
        "مرحبًا بك في AI Digital. اختر القسم المناسب لتصفح المنتجات.\n\n🎧 الدعم الفني:",
        "Welcome to AI Digital. Choose a category to browse products.\n\n🎧 Customer support:")
    text += "\n@SAAI2030\n@SAAID2030"
    send_menu(cid, text, keyboard(cid)["inline_keyboard"])



def send_start_keyboard(cid, language, *, text=None):
    telegram(
        "sendMessage", chat_id=cid,
        text=text if text is not None else localized(language, "اضغط «ابدأ» أسفل المحادثة للرجوع للقائمة الرئيسية.", "Tap Start below the chat to return to the main menu."),
        reply_markup={
            "keyboard": [[button(localized(language, *START_LABELS))]],
            "is_persistent": True, "resize_keyboard": True,
        },
    )


def start_keyboard(cid, *, show_hint=True):
    with db() as connection:
        connection.execute("INSERT OR IGNORE INTO subscribers(cid,language,enabled) VALUES (?,'en',1)", (cid,))
    language, _ = preference(cid)
    if show_hint:
        send_start_keyboard(cid, language)
    return language


def store_request(path, body=None):
    headers = {"User-Agent": "AiDigitalBot/1.0"}
    if body is not None:
        headers.update({"Content-Type": "application/json",
                        "Authorization": "Bearer " + os.environ["STOCK_NOTIFICATIONS_SECRET"]})
    request = urllib.request.Request(STORE_URL + path, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        try:
            result = json.load(error)
            return error.code, result if isinstance(result, dict) else {}
        except (OSError, ValueError):
            return error.code, {}
    except (OSError, ValueError):
        return 503, {}


def category_rows(language, key, catalog):
    back = button(localized(language, "↩️ التصنيفات", "↩️ Categories"), callback_data="ramzoon:home")
    rows = []
    if any(category["id"] == key for category in catalog.get("categories", [])):
        rows.append([button(localized(language, "عرض القسم في الميني آب", "View category in Mini App"),
                            web_app={"url": store_link(category=key)})])
    rows.append([back,
                 button(localized(language, "🔄 تحديث", "🔄 Refresh"),
                        callback_data=REFRESH_CATEGORY_PREFIX + key, style="primary")])
    return rows


def catalog_product_rows(language, key, catalog):
    rows = []
    for pid, product in catalog.get("products", {}).items():
        if product.get("category") != key:
            continue
        owner_key = next((item for item, product_id in OWNER_PRODUCT_IDS.items() if product_id == pid), None)
        title = (product_title(owner_key, language, shortened=True) if owner_key else product["name"][language == "en"])
        callback = OWNER_PRODUCTS[owner_key].action if owner_key else balance_checkout.ITEM + inventory_product_token(pid)
        item = button(f"{title[:42]} · ${Decimal(str(product['price'])):.2f}", callback_data=callback,
                      style="success" if product.get("checkout_stock", 0) > 0 else "danger")
        if owner_key:
            apply_button_icon(item, owner_key, bot_icons())
        rows.append([item])
    return rows


def show_catalog_product(cid, language, token, *, return_from_topup=False):
    status, catalog = store_request("/api/catalog")
    if status != 200:
        return send_menu(cid, localized(language, "تعذر تحميل المنتج الآن.", "Product is currently unavailable."),
                         [[button(localized(language, "رجوع", "Back"), callback_data="ramzoon:home")]])
    for pid, product in catalog.get("products", {}).items():
        if inventory_product_token(pid) != token:
            continue
        index = language == "en"
        owner_key = next((key for key, product_id in OWNER_PRODUCT_IDS.items() if product_id == pid), None)
        title = product_title(owner_key, language) if owner_key else product["name"][index]
        description = (owner_setting(f"desc:{language}:{owner_key}") if owner_key else "") or product["desc"][index]
        quantity = product.get("checkout_stock", 0)
        price = f"${Decimal(str(product['price'])):.2f}"
        balance_line = ""
        if return_from_topup:
            code, fresh = balance_checkout.request(sys.modules[__name__], "inspect", cid, product_id=pid)
            if code == 200:
                price, quantity = usd_amount(fresh["price_cents"]), fresh["stock"]
                balance = usd_amount(fresh["balance_cents"])
                balance_line = localized(language, f"\nرصيدك الحالي: {balance}", f"\nCurrent balance: {balance}")
            else:
                return send_menu(cid, localized(language, "تعذر تحديث المنتج والرصيد. أعد المحاولة.",
                                                "Could not refresh the product and balance. Try again."),
                                 [[balance_checkout.back_button(sys.modules[__name__], language, token)]])
        text = f"{title}\n\n{description[:2500]}\n\n{price} · {stock_line(language, quantity)}{balance_line}"
        category = product["category"]
        rows = []
        if quantity > 0:
            rows.append([balance_checkout.buy_button(sys.modules[__name__], language, token)])
        rows.append([button(localized(language, "فتح في الميني آب", "Open in Mini App"),
                            web_app={"url": store_link(pid)}, style="primary"),
                     button(localized(language, "↩️ رجوع", "↩️ Back"),
                            callback_data=CHATGPT_CATEGORY if category == "gpt" else CATEGORY_PREFIX + category)])
        return send_menu(cid, text, rows)
    return welcome(cid)


def show_category(cid, language, key):
    for category, ar, en in FOX_CATEGORIES:
        if category != key:
            continue
        title = category_title(key, ar, en, language)
        catalog_key = "gpt" if key == "chatgpt" else key
        status, catalog = store_request("/api/catalog")
        rows = catalog_product_rows(language, catalog_key, catalog) if status == 200 else []
        if status != 200:
            title += "\n\n" + localized(language, "تعذر تحميل المنتجات الآن.", "Products are currently unavailable.")
        elif not rows:
            title += "\n\n" + localized(language, "لا توجد منتجات في هذا القسم حاليًا.", "There are no products in this category yet.")
        navigation = category_rows(language, catalog_key, catalog if status == 200 else {})
        navigation[-1][-1]["callback_data"] = REFRESH_CATEGORY_PREFIX + key
        return send_menu(cid, title, rows + navigation)
    return welcome(cid)


def show_telegram_apple_pay(cid, language, *, show_products=False):
    if show_products:
        return show_category(cid, language, "chatgpt")
    return show_apple_pay(cid, language)


def show_chatgpt_go(cid, language):
    return show_owner_product(cid, language, "go")


def show_owner_product(cid, language, key):
    pid = OWNER_PRODUCT_IDS.get(key)
    if pid:
        return show_catalog_product(cid, language, inventory_product_token(pid))


def show_apple_pay(cid, language):
    return show_owner_product(cid, language, "apple")


def show_customer_orders(cid, language):
    status, result = balance_checkout.request(sys.modules[__name__], "list", cid)
    labels = {
        "awaiting_balance": ("بانتظار شحن الرصيد", "Awaiting Balance"),
        "pending_confirmation": ("بانتظار التأكيد", "Pending Confirmation"),
        "paid": ("مدفوع · جاري التسليم", "Paid · awaiting delivery"),
        "delivered": ("تم التسليم", "Delivered"), "cancelled": ("ملغى", "Cancelled"),
        "failed": ("لم يكتمل", "Failed"), "refunded": ("تم الاسترداد", "Refunded"),
        "legacy": ("طلب سابق", "Earlier request"),
    }
    lines = [localized(language, "طلباتي", "My orders")]
    rows = []
    if status != 200:
        lines.append(localized(language, "تعذر تحميل الطلبات.", "Could not load your orders."))
    elif not result.get("orders"):
        lines.append(localized(language, "ما عندك طلبات إلى الآن.", "You have no orders yet."))
    else:
        for order in result["orders"][:10]:
            title = (order["name"] or ["ChatGPT Plus · Apple Pay"] * 2)[language == "en"]
            state = localized(language, *labels[order["status"]])
            lines.append(f"#{order['id']} · {title} · {usd_amount(order['unit_cents'])}\n{state}")
            if order["status"] in ("awaiting_balance", "pending_confirmation", "legacy"):
                token = inventory_product_token(order["product_id"])
                label = localized(language, f"إكمال شراء الطلب #{order['id'][:8]}",
                                  f"Continue order #{order['id'][:8]}")
                destination = balance_checkout.RETURN if order["status"] == "legacy" else balance_checkout.PREFIX + "open:"
                rows.append([button(label, callback_data=destination + token)])
    rows.append([button(localized(language, "↩️ رجوع", "↩️ Back"), callback_data="ramzoon:home")])
    return send_menu(cid, "\n\n".join(lines), rows)


class LegacyAdminTelegram:
    def call(self, method, **params):
        try:
            self.last_error = None
            return telegram(method, **params)
        except TelegramError as error:
            self.last_error = {"code": error.code, "retry_after": error.retry_after}
            return None


@lru_cache(maxsize=1)
def legacy_admin():
    import bot
    bot.ADMIN_ID = ADMIN_ID
    bot.storefront.home = lambda _api, cid: welcome(cid)
    return bot


def legacy_owner_message(cid, message):
    if cid != ADMIN_ID or message.get("from", {}).get("id") != ADMIN_ID:
        return False
    # Start the legacy command handlers once the owner opens the restored panel.
    if not legacy_admin.cache_info().currsize and not message.get("reply_to_message"):
        return False
    bot = legacy_admin()
    api = LegacyAdminTelegram()
    return any(handler(api, message) for handler in (
        bot.handle_private_message, bot.customer_inbox.handle, bot.handle_admin_delivery,
        bot.handle_info_icon, bot.handle_info_warranty, bot.handle_admin_product, bot.handle_receipt,
    ))


def record_customer_activity(connection, event_key, user, action, detail="", occurred_at=None):
    cid = user.get("id")
    if type(cid) is not int or cid <= 0 or cid in admin_ids():
        return
    username = user.get("username") or ""
    if not isinstance(username, str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,64}", username):
        username = ""
    if type(occurred_at) is not int or occurred_at <= 0:
        occurred_at = int(time.time())
    connection.execute(
        "INSERT OR IGNORE INTO customer_activity(event_key,cid,username,action,detail,occurred_at) VALUES (?,?,?,?,?,?)",
        (event_key, cid, username, action, detail[:100], occurred_at),
    )


def button_activity(value, language):
    if value in CUSTOMER_BUTTONS:
        return CUSTOMER_BUTTONS[value], ""
    if value == CHATGPT_CATEGORY:
        return "فتح قسم", category_title("chatgpt", "شات جي بي تي", "ChatGPT", language)
    if value.startswith((CATEGORY_PREFIX, REFRESH_CATEGORY_PREFIX)):
        refresh = value.startswith(REFRESH_CATEGORY_PREFIX)
        key = value.removeprefix(REFRESH_CATEGORY_PREFIX if refresh else CATEGORY_PREFIX)
        for category, ar, en in FOX_CATEGORIES:
            if key == category:
                return ("حدّث قسم" if refresh else "فتح قسم"), category_title(key, ar, en, language)
    if value.startswith((PAYMENT_DETAILS_PREFIX, RECEIPT_PREFIX)):
        prefix = PAYMENT_DETAILS_PREFIX if value.startswith(PAYMENT_DETAILS_PREFIX) else RECEIPT_PREFIX
        name = RECEIPT_METHODS.get(value.removeprefix(prefix))
        if name:
            return ("فتح بيانات طريقة الشحن" if prefix == PAYMENT_DETAILS_PREFIX else "اختار إرفاق إيصال لطريقة الشحن"), name
    if value in (SHOW_PRODUCT, SHOW_TELEGRAM_APPLE_PAY):
        return "فتح منتج", product_title("apple", language)
    if value == SHOW_CHATGPT_GO:
        return "فتح منتج", product_title("go", language)
    if value.startswith(OWNER_PRODUCT_PREFIX):
        key = value.removeprefix(OWNER_PRODUCT_PREFIX)
        if key in OWNER_PRODUCTS and OWNER_PRODUCTS[key].action == value:
            return "فتح منتج", product_title(key, language)
    if value.startswith(CONFIRM_ORDER) and re.fullmatch(r"[0-9]{1,8}", value.removeprefix(CONFIRM_ORDER)):
        return "ضغط تأكيد الطلب", TELEGRAM_APPLE_PAY_TITLE
    return None


def record_button_activity(update, callback, cid, value, language):
    if cid in admin_ids():
        return
    chat = callback.get("message", {}).get("chat", {})
    if chat.get("type") != "private" or chat.get("id") != cid:
        return
    action = button_activity(value, language)
    if action:
        event_id = update.get("update_id")
        event_key = f"update:{event_id}" if type(event_id) is int else f"callback:{callback['id']}"
        with db() as connection:
            record_customer_activity(connection, event_key, callback["from"], *action)


def record_message_activity(message, command):
    user = message.get("from", {})
    cid = message["chat"]["id"]
    if user.get("id") != cid or cid in admin_ids():
        return
    message_id = message.get("message_id")
    if type(message_id) is not int:
        return
    text = (message.get("text") or "").strip()
    detail = ""
    if command == "/start":
        action = "أرسل /start"
        payload = text.partition(" ")[2].strip()
        if payload == "topup":
            detail = "شحن الرصيد"
        elif payload == "applepay":
            detail = TELEGRAM_APPLE_PAY_TITLE
        elif payload.startswith("receipt-"):
            name = RECEIPT_METHODS.get(payload.removeprefix("receipt-"))
            if name:
                detail = f"إرفاق إيصال · {name}"
    elif text in START_LABELS:
        action = "فتح القائمة الرئيسية"
    elif command == "/language":
        action = "طلب تبديل اللغة"
    elif command == "/stop":
        action = "طلب إيقاف الإشعارات"
    else:
        return
    with db() as connection:
        record_customer_activity(connection, f"message:{cid}:{message_id}", user, action, detail, message.get("date"))


def owner_activity(cid, args):
    if len(args) > 2 or any(not re.fullmatch(r"0|[1-9][0-9]{0,15}", part) for part in args):
        return
    customer = int(args[0]) if args else 0
    cursor = int(args[1]) if len(args) == 2 else 0
    where = []
    params = []
    if customer:
        where.append("cid=?")
        params.append(customer)
    if cursor:
        where.append("id<?")
        params.append(cursor)
    sql = "SELECT * FROM customer_activity"
    if where:
        sql += " WHERE " + " AND ".join(where)
    with db() as connection:
        events = connection.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, ACTIVITY_PAGE_SIZE + 1)).fetchall()
    visible = events[:ACTIVITY_PAGE_SIZE]
    title = f"نشاط العميل {customer}" if customer else "نشاط البوت"
    lines = [f"<b>📊 {title}</b>", "التوقيت بتوقيت الرياض."]
    if not visible:
        lines.append("ما فيه نشاط مسجّل هنا إلى الآن.")
    for event in visible:
        stamp = datetime.fromtimestamp(event["occurred_at"], RIYADH_TIME).strftime("%Y-%m-%d %H:%M:%S")
        identity = "@" + event["username"] if event["username"] else "بدون يوزر"
        action = event["action"] + (f" · {event['detail']}" if event["detail"] else "")
        lines.append(f"<b>{html.escape(identity)}</b> · <code>{event['cid']}</code>\n"
                     f"{html.escape(action)}\n<code>{stamp}</code>")
    buttons = []
    if not customer:
        customers = {}
        for event in visible:
            customers.setdefault(event["cid"], event)
        for event in customers.values():
            identity = "@" + event["username"] if event["username"] else str(event["cid"])
            buttons.append([button(f"نشاط {identity}", callback_data=f"owner:activity:{event['cid']}")])
    if len(events) > ACTIVITY_PAGE_SIZE:
        buttons.append([button("الأقدم", callback_data=f"owner:activity:{customer}:{visible[-1]['id']}")])
    buttons.append([button("تحديث", callback_data=f"owner:activity:{customer}"),
                    button("كل النشاط" if customer else "لوحة التحكم",
                           callback_data="owner:activity" if customer else "admin")])
    return send_menu(cid, "\n\n".join(lines), buttons, parse_mode="HTML")


def process_update(update):
    callback = update.get("callback_query")
    if callback:
        cid = callback.get("from", {}).get("id")
        if not isinstance(cid, int) or cid <= 0:
            return
        WELCOME_NAMES[cid] = str(callback.get("from", {}).get("first_name") or "")[:128]
        value = callback.get("data", "")
        if value.startswith("offers:"):
            offer_campaigns.public_callback(sys.modules[__name__], callback, cid)
            return
        if value.startswith(BOT_ICON_PREFIX):
            handle_icon_callback(callback, cid, value)
            return
        if value == "admin" or value.startswith(OWNER_PREFIX):
            if not owner_callback_allowed(callback, cid):
                telegram("answerCallbackQuery", callback_query_id=callback["id"], text="هذه اللوحة للمالك فقط.")
                return
            telegram("answerCallbackQuery", callback_query_id=callback["id"])
            if value == "admin":
                owner_panel(cid)
            else:
                owner_catalog_action(cid, value)
            return
        language, enabled = preference(cid)
        record_button_activity(update, callback, cid, value, language)
        if value.startswith("ramzoon:"):
            telegram("answerCallbackQuery", callback_query_id=callback["id"])
            private_chat = callback.get("message", {}).get("chat", {})
            private_customer = private_chat.get("type") == "private" and private_chat.get("id") == cid
            if value.startswith(balance_checkout.PREFIX):
                balance_checkout.handle(sys.modules[__name__], cid, language, callback, value)
            elif value.startswith(balance_checkout.RETURN):
                if private_customer:
                    show_catalog_product(cid, language, value.removeprefix(balance_checkout.RETURN), return_from_topup=True)
            elif value == "ramzoon:my-orders":
                if private_customer:
                    show_customer_orders(cid, language)
            elif value == CHATGPT_CATEGORY:
                show_category(cid, language, "chatgpt")
            elif value == EXTERNAL_PAYMENT_MENU:
                external_payments_menu(cid, language)
            elif value == COUPON_MENU:
                send_menu(cid, localized(
                    language, "أكواد الخصم غير متاحة حاليًا للشراء من الرصيد.",
                    "Discount codes are currently unavailable for wallet purchases.",
                ), [[button(localized(language, "رجوع", "Back"), callback_data="ramzoon:home")]])
            elif value == ORDER_GUIDE:
                send_menu(cid, localized(
                    language, "اختر القسم والمنتج، اضغط «شراء الآن» ثم أكد الشراء من رصيدك. تابع طلبك من «طلباتي».",
                    "Choose a category and product, tap Buy now, and confirm the purchase from your balance. Track your order in My orders.",
                ), [[button(localized(language, "رجوع", "Back"), callback_data="ramzoon:home")]])
            elif value.startswith(PAYMENT_DETAILS_PREFIX):
                method = value.removeprefix(PAYMENT_DETAILS_PREFIX)
                if method in RECEIPT_METHODS and callback.get("message", {}).get("chat", {}).get("type") == "private":
                    payment_details(cid, language, method)
            elif value == RECEIPT_MENU:
                receipt_menu(cid, language)
            elif value.startswith(RECEIPT_PREFIX):
                method = value.removeprefix(RECEIPT_PREFIX)
                if method in RECEIPT_METHODS:
                    prompt_receipt(cid, language, method)
            elif value.startswith((CATEGORY_PREFIX, REFRESH_CATEGORY_PREFIX)):
                show_category(cid, language, value.split(":", 2)[-1])
            elif value.startswith("ramzoon:catalog-item:"):
                show_catalog_product(cid, language, value.rsplit(":", 1)[-1])
            elif value == SHOW_PRODUCT:
                show_apple_pay(cid, language)
            elif value == SHOW_TELEGRAM_APPLE_PAY:
                show_telegram_apple_pay(cid, language)
            elif value == SHOW_CHATGPT_GO:
                show_chatgpt_go(cid, language)
            elif value.startswith(OWNER_PRODUCT_PREFIX):
                key = value.removeprefix(OWNER_PRODUCT_PREFIX)
                product = OWNER_PRODUCTS.get(key)
                if product and product.action == value:
                    show_owner_product(cid, language, key)
            elif value.startswith(CONFIRM_ORDER):
                if private_customer:
                    show_apple_pay(cid, language)
            elif value == "ramzoon:home":
                welcome(cid)
            return
        if (cid == ADMIN_ID and not value.startswith("notifications:") and value != "ads:stop"
                and callback.get("message", {}).get("chat", {}).get("type") == "private"):
            telegram("answerCallbackQuery", callback_query_id=callback["id"])
            bot = legacy_admin()
            api = LegacyAdminTelegram()
            if not bot.customer_inbox.action(api, cid, value):
                bot.action(api, cid, value)
            return
        if value in ("notifications:off", "ads:stop"):
            subscribe(cid, False)
        elif value == "notifications:on":
            subscribe(cid, True)
        elif value == "notifications:language":
            new_language = "ar" if language == "en" else "en"
            subscribe(cid, enabled, new_language)
        telegram("answerCallbackQuery", callback_query_id=callback["id"])
        if value == "notifications:language":
            send_start_keyboard(cid, new_language)
        welcome(cid)
        return
    message = update.get("message", {})
    if message.get("chat", {}).get("type") != "private":
        return
    cid = message["chat"]["id"]
    WELCOME_NAMES[cid] = str(message.get("from", {}).get("first_name") or message["chat"].get("first_name") or "")[:128]
    text = str(message.get("text", "")).strip()
    command = text.split(maxsplit=1)[0].split("@")[0] if text else ""
    record_message_activity(message, command)
    if command == "/offers":
        offer_campaigns.consent_menu(sys.modules[__name__], cid)
        return
    if text in START_LABELS:
        cancel_receipt_prompt(cid)
        welcome(cid)
        return
    if command in ("/admin", "/myid"):
        if message.get("from", {}).get("id") != cid:
            return
        if command == "/admin" and cid in admin_ids():
            owner_panel(cid)
            return
        language, _ = preference(cid)
        label = localized(language, "رقم حسابك في تيليجرام", "Your Telegram user ID")
        hint = localized(language, "لوحة التحكم غير مفعّلة لهذا الحساب.", "The admin panel is not enabled for this account.")
        details = f"{label}: <code>{cid}</code>"
        return send_menu(cid, f"{hint}\n{details}" if command == "/admin" else details, [], parse_mode="HTML")
    is_admin_message = cid in admin_ids() and message.get("from", {}).get("id") == cid
    if is_admin_message:
        if offer_campaigns.reply(sys.modules[__name__], cid, message, text):
            return
        if handle_note_reply(cid, message, text):
            return
        if handle_wallet_credit_reply(cid, message, text) or handle_owner_edit_reply(cid, message, text) or handle_icon_reply(message, cid):
            return
        if telegram_product_admin.reply(sys.modules[__name__], cid, message, text):
            return
        if handle_inventory_message(cid, text):
            return
    if command == "/cancel" and cancel_receipt_prompt(cid):
        language, _ = preference(cid)
        send_menu(cid, localized(language, "تم إلغاء إرفاق الصورة.", "Receipt upload canceled."), [])
        return
    if is_admin_message:
        if command == "/botadmin":
            icon_panel(cid)
            return
        if command not in ("/start", "/stop", "/language") and legacy_owner_message(cid, message):
            return
    if not command.startswith("/") and handle_external_receipt(cid, message):
        return
    if command == "/start":
        cancel_receipt_prompt(cid)
        language = start_keyboard(cid, show_hint=False)
        telegram("sendPhoto", chat_id=cid, photo=Path(__file__).with_name("welcome_banner.png"))
        send_start_keyboard(cid, language, text=localized(
            language, "👋 أهلًا بك في Ai Digital!", "👋 Welcome to Ai Digital!"))
        args = text.split(maxsplit=1)
        if len(args) == 2 and args[1] == "topup":
            external_payments_menu(cid, language)
            return
        if len(args) == 2 and args[1].startswith("receipt-"):
            method = args[1].removeprefix("receipt-")
            if method in RECEIPT_METHODS:
                prompt_receipt(cid, language, method)
                return
        if len(args) == 2 and re.fullmatch(r"p-[a-z][a-z0-9-]{0,60}", args[1]):
            show_catalog_product(cid, language, inventory_product_token(args[1][2:]))
            return
        if text.split()[1:] == ["applepay"]:
            show_apple_pay(cid, language)
            return
        welcome(cid, include_greeting=False)
        return
    elif command == "/stop":
        subscribe(cid, False)
    elif command == "/language":
        language, enabled = preference(cid)
        new_language = "ar" if language == "en" else "en"
        subscribe(cid, enabled, new_language)
        send_start_keyboard(cid, new_language)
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


def deliver_receipt_alert():
    recipients = admin_ids()
    placeholders = ",".join("?" for _ in recipients)
    with db() as connection:
        receipt = connection.execute(
            "SELECT r.*,a.admin_id FROM receipt_admin_alerts a JOIN external_receipts r ON r.id=a.receipt_id "
            f"WHERE a.status='pending' AND a.retry_at<=? AND a.admin_id IN ({placeholders}) "
            "ORDER BY r.id,a.admin_id LIMIT 1", (int(time.time()), *recipients),
        ).fetchone()
    if not receipt:
        return False
    status, retry_at = "sent", 0
    try:
        send_receipt_photo(receipt["admin_id"], receipt)
    except TelegramError as error:
        if error.code in (400, 403):
            status = "unavailable"
        else:
            status = "pending"
            retry_at = int(time.time()) + max(15, min(error.retry_after, 3600))
    with db() as connection:
        connection.execute(
            "UPDATE receipt_admin_alerts SET status=?,retry_at=? WHERE receipt_id=? AND admin_id=?",
            (status, retry_at, receipt["id"], receipt["admin_id"]),
        )
        if receipt["admin_id"] == ADMIN_ID:
            connection.execute("UPDATE external_receipts SET alert_status=?,retry_at=? WHERE id=?",
                               (status, retry_at, receipt["id"]))
    return True


def delivery_loop():
    while True:
        try:
            receipt_worked = deliver_receipt_alert()
            stock_worked = deliver_one()
            time.sleep(0.06 if receipt_worked or stock_worked else 1)
        except Exception as error:
            print("Notification worker error:", type(error).__name__, flush=True)
            time.sleep(5)


def offer_delivery_loop():
    while True:
        try:
            worked = offer_campaigns.deliver(sys.modules[__name__])
            time.sleep(0.12 if worked else 1)
        except Exception as error:
            print("Offer worker error:", type(error).__name__, flush=True)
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
            return self.respond(200, {"status": "ok", "mode": "notifications", "bot": BOT_USERNAME,
                                      "mini_app": MINI_APP_READY, "profile_ready": PROFILE_READY,
                                      "shared_admin_enabled": len(admin_ids()) > 1})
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


def sync_profile():
    name = "Ai Digital"
    arabic = "Ai Digital | اشتراكات رقمية وأدوات الذكاء الاصطناعي. تصفّح المنتجات وتابع طلباتك وتوفّر المخزون."
    english = "Ai Digital | Digital subscriptions and AI tools. Browse products and follow your orders and stock updates."
    ready = True
    for locale, bio in (("", english), ("ar", arabic), ("en", english)):
        for method, field, value in (("Name", "name", name),
                                     ("ShortDescription", "short_description", bio),
                                     ("Description", "description", bio)):
            try:
                current = telegram("getMy" + method, language_code=locale)
                if current.get(field) != value:
                    telegram("setMy" + method, language_code=locale, **{field: value})
                    current = telegram("getMy" + method, language_code=locale)
                ready = ready and current.get(field) == value
            except TelegramError as error:
                print(f"Telegram profile update failed: {method} ({error.code})", flush=True)
                ready = False
    return ready


def main():
    global BOT_USERNAME, MINI_APP_READY, PROFILE_READY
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
    PROFILE_READY = sync_profile()
    telegram("setMyCommands", commands=[
        {"command": "start", "description": "ابدأ — القائمة الرئيسية | Start — Main menu"},
        {"command": "stop", "description": "إيقاف الإشعارات | Stop notifications"},
        {"command": "language", "description": "اللغة | Language"},
        {"command": "offers", "description": "الاشتراك أو إلغاء العروض | Offer preferences"},
    ])
    telegram("setChatMenuButton", menu_button={"type": "commands"})
    if telegram("getChatMenuButton").get("type") != "commands":
        raise RuntimeError("Telegram commands menu was not configured")
    MINI_APP_READY = any(
        item.get("web_app", {}).get("url") == store_link()
        for row in keyboard(ADMIN_ID)["inline_keyboard"] for item in row
    )
    server = ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "8080"))), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="notification-http").start()
    threading.Thread(target=delivery_loop, daemon=True, name="notification-delivery").start()
    threading.Thread(target=offer_delivery_loop, daemon=True, name="offer-delivery").start()
    threading.Thread(target=balance_checkout.delivery_loop, args=(sys.modules[__name__],),
                     daemon=True, name="wallet-delivery").start()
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
