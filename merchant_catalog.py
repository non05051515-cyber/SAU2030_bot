"""Merchant catalogue and owner-configured product announcements."""
import re
from itertools import zip_longest
from decimal import Decimal, ROUND_HALF_UP

import product_announcements
import storefront as s
import button_layout as bl
import owner_buttons
import owner_stock

APPLE = "custom_chatgpt_plus_applepay"
RESET = "merchant_catalog_public_selection_20261119"
CATEGORY_NAMES = {
    "chatgpt": ("🤖 ChatGPT", "🤖 ChatGPT"),
    "claude": ("✳️ Claude", "✳️ Claude"),
    "youtube": ("▶️ YouTube", "▶️ YouTube"),
    "capcut": ("✂️ CapCut", "✂️ CapCut"),
    "canva": ("🎨 Canva", "🎨 Canva"),
}
FEATURED_IDS = ()
BRAND_SEED_KEY = "soqid_five_brand_catalog_20261209_v1"
PAGE_SIZE = 15
# Welcome buttons حسابات AI / مفاتيح API read the same central catalog the
# mini-app admin panel edits (admin_products, synced to soqid.app).  The
# editable category_id (ai_accounts / api_keys) decides first, so the owner
# can move any product between the two buttons from the panel; otherwise
# brand-category AI products are accounts unless the name says key/credit.
MINI_SECTION_ORDER = ["chatgpt", "youtube", "canva", "gemini", "capcut", "claude", "grok", "netflix", "iptv", "perplexity", "spotify", "discord", "telegram", "duolingo", "microsoft", "adobe", "figma", "notion", "midjourney", "runway", "elevenlabs", "suno", "leonardo", "ideogram", "luma", "kling", "pika", "cursor", "copilot", "deepseek", "other"]
MINI_SECTION_NAMES = {"chatgpt": "ChatGPT", "youtube": "YouTube", "canva": "Canva", "gemini": "Gemini", "capcut": "CapCut", "claude": "Claude", "grok": "Grok", "netflix": "NETFLIX", "iptv": "IPTV", "perplexity": "Perplexity", "spotify": "Spotify", "discord": "Discord", "telegram": "Telegram", "duolingo": "Duolingo", "microsoft": "Microsoft", "adobe": "Adobe", "figma": "Figma", "notion": "Notion", "midjourney": "Midjourney", "runway": "Runway", "elevenlabs": "ElevenLabs", "suno": "Suno", "leonardo": "Leonardo", "ideogram": "Ideogram", "luma": "Luma", "kling": "Kling", "pika": "Pika", "cursor": "Cursor", "copilot": "Copilot", "deepseek": "DeepSeek", "other": "منتجات أخرى"}
# These folders use the existing mini products, prices and stock records.
STREAMING_FOLDERS = {
    "shahid": ("شاهد", "Shahid"),
    "osn": ("OSN", "OSN"),
}
MINI_SECTION_ORDER.extend(STREAMING_FOLDERS)
MINI_SECTION_NAMES.update({key: names[0] for key, names in STREAMING_FOLDERS.items()})

AI_SECTIONS = {
    "ai_accounts": ("🤖 حسابات AI", "🤖 AI Accounts"),
    "api_keys": ("🔑 مفاتيح API", "🔑 API Keys"),
}
AI_BRAND_CATEGORIES = {
    "chatgpt", "claude", "gemini", "grok", "perplexity", "cursor",
    "copilot", "midjourney", "openai", "anthropic", "deepseek", "qwen",
    "kimi", "sora", "veo", "kling", "runway", "elevenlabs", "suno",
}
KEY_WORDS = ("api key", "apikey", "api credit", "cdk", "token",
             "مفتاح", "مفاتيح", "رصيد api", "كود تفعيل")
ACCOUNT_WORDS = ("account", "حساب", "subscription", "اشتراك", "chatgpt",
                 "claude", "gemini", "grok", "perplexity", "cursor",
                 "copilot", "midjourney", "openai", "anthropic", "deepseek")
NON_AI_WORDS = ("youtube", "يوتيوب", "capcut", "canva", "netflix",
                "spotify", "vpn", "office", "windows", "adobe", "disney",
                "shahid", "steam", "xbox", "playstation", "nitro")


def classify_ai_product(category_id, name):
    category = str(category_id or "").strip().lower()
    if category in AI_SECTIONS:
        return category
    text = str(name or "").strip().lower()
    if any(w in text for w in KEY_WORDS) or " api" in text or text.startswith("api"):
        return "api_keys"
    if category in AI_BRAND_CATEGORIES:
        return "ai_accounts"
    if any(w in text for w in NON_AI_WORDS):
        return None
    if any(w in text for w in ACCOUNT_WORDS):
        return "ai_accounts"
    return None


def ai_catalog():
    groups = {section: [] for section in AI_SECTIONS}
    try:
        with s.db() as db:
            rows = db.execute(
                "SELECT pid, name, category_id FROM admin_products "
                "WHERE substr(pid, 1, 7) = 'custom_' ORDER BY rowid").fetchall()
    except Exception:
        return groups
    for pid, name, category_id in rows:
        section = classify_ai_product(category_id, name) if s.product_visible(pid) else None
        if section:
            groups[section].append(pid)
    return groups


def product_style(pid):
    return "success" if stock(pid) > 0 else "danger"


def category_style(ids):
    # Category buttons are transparent/default while any product is in
    # stock; red only when every central-catalog product is unavailable.
    return None if any(stock(pid) > 0 or s.in_stock(pid) for pid in ids) else "danger"


def _ensure_settings_schema():
    """Keep settings reads safe when the SQLite path changes during tests or runtime."""
    with s.db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS merchant_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def setup():
    with s.db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS merchant_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS merchant_announcement_stock (
            pid TEXT PRIMARY KEY, stock INTEGER NOT NULL, available INTEGER NOT NULL
        )""")
    # The previous RESET migration was intentionally disabled: it hid existing
    # products and rewrote the Apple Pay listing. Keep existing records intact.
    _seed_ai_catalog()
    _seed_brand_catalog()


def _seed_ai_catalog():
    key = "soqid_ai_catalog_seed_20261208_v1"
    products = [
        ("custom_claude_ai_account", "حساب Claude", "Claude Account", "49.00", "ai_accounts"),
        ("custom_openai_api_key", "مفتاح OpenAI API", "OpenAI API Key", "89.00", "api_keys"),
        ("custom_runway_credit", "رصيد Runway", "Runway Credit", "59.00", "ai_accounts"),
    ]
    description_ar = "منتج تجريبي. أضف المخزون الفعلي والوصف النهائي من لوحة المالك قبل تفعيل البيع."
    description_en = "Setup listing. Add real inventory and final offer details in the owner panel before enabling sales."
    with s.db() as db:
        if db.execute("SELECT 1 FROM content_migrations WHERE key=?", (key,)).fetchone():
            return
        db.executemany(
            "INSERT OR IGNORE INTO admin_categories(cid,name,created_at) VALUES (?,?,?)",
            [("ai_accounts", "حسابات AI", s.now_saudi()), ("api_keys", "مفاتيح API", s.now_saudi())],
        )
        for pid, name_ar, name_en, price_sar, category in products:
            usd = (Decimal(price_sar) / s.RATE).quantize(Decimal(".01"), rounding=s.ROUND_HALF_UP)
            db.execute(
                "INSERT OR IGNORE INTO admin_products(pid,name,description,price_sar,available,created_at,category_id,price_usd,stock) VALUES (?,?,?,?,?,?,?,?,?)",
                (pid, name_ar, description_ar, price_sar, 0, s.now_saudi(), category, str(usd), 0),
            )
            db.execute("INSERT OR REPLACE INTO product_visibility VALUES (?,1)", (pid,))
            db.execute("INSERT OR REPLACE INTO product_prices VALUES (?,?,?)", (pid, price_sar, "SAR"))
            db.executemany(
                "INSERT OR REPLACE INTO product_text(pid,field,lang,value) VALUES (?,?,?,?)",
                [(pid, "name", "ar", name_ar), (pid, "name", "en", name_en),
                 (pid, "description", "ar", description_ar), (pid, "description", "en", description_en)],
            )
        db.execute("INSERT INTO content_migrations VALUES (?,?)", (key, s.now_saudi()))



def _seed_brand_catalog():
    products = [["chatgpt","ChatGPT Plus · شهر · شحن رسمي","ChatGPT Plus 1 Month official recharge CDK",None,"اشتراك ChatGPT Plus لمدة شهر. تفاصيل التفعيل والضمان حسب العرض."],["chatgpt","ChatGPT Go · شهر · شحن رسمي","ChatGPT Go 1 Month official recharge CDK",None,"اشتراك ChatGPT Go لمدة شهر. تفاصيل التفعيل والضمان حسب العرض."],["chatgpt","ChatGPT Pro · 100$ · شهر","ChatGPT PRO $100 1 Month official recharge",None,"عرض ChatGPT Pro بقيمة 100 دولار لمدة شهر كما ورد؛ يلزم تأكيد التفاصيل."],["chatgpt","ChatGPT API · 500M tokens · 6 أيام","ChatGPT API 500M tokens · 6D","19.70","رصيد API بسعة 500 مليون رمز لمدة 6 أيام حسب العرض الظاهر."],["chatgpt","ChatGPT API · 100M tokens · 3 أيام","ChatGPT API 100M tokens · 3D","4.80","رصيد API بسعة 100 مليون رمز لمدة 3 أيام حسب العرض الظاهر."],["chatgpt","ChatGPT API · 50M tokens · يومان","ChatGPT API 50M tokens · 2D","2.90","رصيد API بسعة 50 مليون رمز لمدة يومين حسب العرض الظاهر."],["chatgpt","ChatGPT API · 10M tokens · يوم","ChatGPT API 10M tokens · 1D","1.20","رصيد API بسعة 10 ملايين رمز لمدة يوم حسب العرض الظاهر."],["chatgpt","ChatGPT Plus · Apple Pay · شهر","ChatGPT PLUS APPLE PAY 1M NW","5.20","اشتراك ChatGPT Plus لمدة شهر عبر Apple Pay حسب العرض الظاهر."],["chatgpt","ChatGPT Business · 5 مقاعد · شهر","ChatGPT Business Team Admin 5 Slot 1m",None,"مقاعد ChatGPT Business لمدة شهر حسب العرض؛ تفاصيل المقاعد والدعوات تحتاج تأكيدًا."],["chatgpt","ChatGPT Plus · PIXPAY","ChatGPT Plus PIXPAY (Codex verified)",None,"عرض ChatGPT Plus عبر PIXPAY؛ تفاصيل التفعيل والضمان حسب العرض."],["chatgpt","ChatGPT Plus · 12 شهرًا","ChatGPT Plus 12 Months official recharge",None,"اشتراك ChatGPT Plus لمدة 12 شهرًا؛ السعر والتفاصيل غير ظاهرة."],["chatgpt","ChatGPT Pro · 200$ · شهر","ChatGPT PRO 200$ 1 Month official recharge",None,"عرض ChatGPT Pro بقيمة 200 دولار لمدة شهر؛ السعر غير ظاهر."],["chatgpt","ChatGPT Plus · UPI · شهر","ChatGPT Plus 1 Month UPI No Warranty",None,"عرض ChatGPT Plus لمدة شهر عبر UPI؛ الاسم الظاهر يذكر عدم وجود ضمان."],["chatgpt","ChatGPT Pro · 500$ · شهر","ChatGPT PRO 500$ 1 Month official recharge",None,"عرض ChatGPT Pro بقيمة 500 دولار لمدة شهر؛ السعر غير ظاهر."],["claude","Claude API · 500M tokens · 6 أيام","Claude API 500M tokens · 6D","20.20","رصيد Claude API بسعة 500 مليون رمز لمدة 6 أيام."],["claude","Claude API · 100M tokens · 3 أيام","Claude API 100M tokens · 3D","5.42","رصيد Claude API بسعة 100 مليون رمز لمدة 3 أيام."],["claude","Claude API · 50M tokens · يومان","Claude API 50M tokens · 2D","2.88","رصيد Claude API بسعة 50 مليون رمز لمدة يومين."],["claude","Claude API · 10M tokens · يوم","Claude API 10M tokens · 1D","1.20","رصيد Claude API بسعة 10 ملايين رمز لمدة يوم."],["claude","Claude API · 500$ · 30 يومًا","Claude API 500$ 30 Days","8.90","رصيد Claude API بقيمة 500 دولار لمدة 30 يومًا."],["claude","Claude API · 100$ · 30 يومًا","Claude API 100$ 30 Days","1.40","رصيد Claude API بقيمة 100 دولار لمدة 30 يومًا."],["youtube","YouTube Premium · شهر","YouTube Premium 1 Month",None,"اشتراك YouTube Premium لمدة شهر؛ تفاصيل الحساب والتفعيل حسب العرض."],["capcut","CapCut Pro · 6 أشهر","CAPCUT PRO 6 MONTHS","12.00","اشتراك CapCut Pro لمدة 6 أشهر."],["capcut","CapCut Pro · شهر · FW","CapCut Pro 1 Month FW","1.50","اشتراك CapCut Pro لمدة شهر؛ نوع العرض FW كما ورد."],["capcut","CapCut Pro · شهر · 650 رصيد","CapCut Pro 1M Individual 650 Credits",None,"اشتراك CapCut Pro لمدة شهر مع 650 رصيدًا؛ السعر غير ظاهر."],["capcut","CapCut Pro · 7 أيام","CapCut Pro 7D","0.39","اشتراك CapCut Pro لمدة 7 أيام."],["capcut","CapCut Pro · شهر · 1600 رصيد","CAPCUT PRO 1M 1600 CREDITS","1.95","اشتراك CapCut Pro لمدة شهر مع 1600 رصيد."],["capcut","CapCut Pro · شهر · 1200 رصيد","CapCut Pro 1200 credits 1M",None,"اشتراك CapCut Pro لمدة شهر مع 1200 رصيد؛ كان ظاهرًا كغير متوفر."],["capcut","CapCut Ultra · شهر · 53K رصيد","CapCut Ultra 1M 53k Credits",None,"اشتراك CapCut Ultra لمدة شهر مع 53 ألف رصيد؛ كان ظاهرًا كغير متوفر."],["canva","Canva Pro Admin · 500 خطوة","Canva Pro Admin 500 Steps to Follow",None,"عرض Canva Pro Admin كما ورد بالصورة؛ راجع طريقة الحساب والضمان قبل التفعيل."]]
    now = s.now_saudi()
    with s.db() as db:
        if db.execute("SELECT 1 FROM content_migrations WHERE key=?", (BRAND_SEED_KEY,)).fetchone():
            return
        db.executemany("INSERT OR IGNORE INTO admin_categories(cid,name,created_at) VALUES (?,?,?)",
                       [(k,v[0],now) for k,v in CATEGORY_NAMES.items()])
        for i,(cat,ar,en,usd,desc) in enumerate(products,1):
            pid=f"custom_soqid_{cat}_{i}"
            sar=str((Decimal(usd)*s.RATE).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)) if usd else "0.00"
            db.execute("""INSERT OR IGNORE INTO admin_products
              (pid,name,description,price_sar,available,created_at,category_id,price_usd,stock)
              VALUES (?,?,?,?,?,?,?,?,?)""",(pid,ar,desc,sar,0,now,cat,usd,0))
            db.execute("INSERT OR REPLACE INTO product_visibility VALUES (?,1)",(pid,))
            db.executemany("INSERT OR IGNORE INTO product_text(pid,field,lang,value) VALUES (?,?,?,?)",
              [(pid,"name","ar",ar),(pid,"name","en",en),(pid,"description","ar",desc),
               (pid,"description","en","Digital offer as listed; activation and warranty details should be confirmed.")])
        db.execute("INSERT INTO content_migrations VALUES (?,?)",(BRAND_SEED_KEY,now))


def catalog():
    result = {section: [] for section in CATEGORY_NAMES}
    with s.db() as db:
        rows = db.execute("""
            SELECT pid, category_id FROM admin_products
            WHERE substr(pid, 1, 7) = 'custom_' ORDER BY rowid
        """).fetchall()
    for pid, category_id in rows:
        if s.product_visible(pid) and category_id in result:
            result[category_id].append(pid)
    return result


def stock(pid):
    return max(0, int(s.product_stock(pid)))


def unit_price(pid, cid):
    currency = s.prefs(cid)[1]
    value = s.amount(pid, currency)
    symbol = "$" if currency == "USD" else "ر.س"
    return f"{value:.2f} {symbol}" if value is not None else "—"


def category_name(cid, category):
    if category in STREAMING_FOLDERS:
        return s.tr(cid, *STREAMING_FOLDERS[category])
    if category in AI_SECTIONS:
        return s.tr(cid, *AI_SECTIONS[category])
    if category in CATEGORY_NAMES:
        return s.tr(cid, *CATEGORY_NAMES[category])
    if category == "direct":
        return s.tr(cid, "منتجات أخرى", "Other products")
    return s.name(category, cid)


def home(api, cid):
    balance = s.wallet_balance(cid) / s.RATE
    text = s.tr(cid,
        "<b>أهلًا بك في SAU2030 DIGITAL</b>\nاشتراكات رقمية بالجملة للتجّار وأصحاب البوتات.\n\n",
        "<b>Welcome to SAU2030 DIGITAL</b>\nWholesale digital subscriptions for merchants and bot owners.\n\n",
    ) + s.tr(cid, f"💰 <b>رصيدك:</b> ${balance:.2f}", f"💰 <b>Balance:</b> ${balance:.2f}")
    rows = [
        [s.btn(s.tr(cid, "🛒 المتجر", "🛒 Shop"), "merchant:shop", style="success")],
        [s.btn(s.tr(cid, "👤 حسابي", "👤 My account"), "wallet"),
         s.btn(s.tr(cid, "💰 شحن الرصيد", "💰 Top up"), "wallet:topup", style="primary")],
        [s.btn(s.tr(cid, "🧾 طلباتي", "🧾 My orders"), "myorders"),
         s.btn(s.tr(cid, "💬 الدعم", "💬 Support"), "support")],
        [s.btn("العربية / English", "settings:lang")],
    ]
    if cid == s.G["ADMIN_ID"]:
        rows += [[s.btn("لوحة الإدارة", "admin", style="primary"),
                  s.btn("إعداد قناة الإعلانات", "merchant:channel", style="primary")]]
    return s.send(api, cid, text, s.kb(rows))


def setting(key, fallback=""):
    _ensure_settings_schema()
    with s.db() as db:
        row = db.execute("SELECT value FROM merchant_settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else fallback


def shop_section_visible(category):
    return setting("shop_section_visible:" + str(category), "1") != "0"


def shop_intro_template(cid, lang=None):
    lang = lang or s.prefs(cid)[0]
    lang = "en" if lang == "en" else "ar"
    key = "shop_intro_" + lang
    if lang == "en":
        fallback = """<b>SOQID AI · SAU2030 DIGITAL</b>
AI accounts, subscriptions and API keys.

💳 Balance: {balance} SAR
Choose a category to see prices and available stock."""
    else:
        fallback = """<b>SOQID AI · SAU2030 DIGITAL</b>
متجر حسابات واشتراكات الذكاء الاصطناعي ومفاتيح API.

💳 رصيدك: {balance} ر.س
اختر قسمًا لعرض السعر والمخزون المتاح."""
    return setting(key, fallback)


def render_shop_intro(cid, balance):
    template = shop_intro_template(cid)
    safe = s.esc(template)
    safe = re.sub(
        r"\[\[tgemoji:(\d+):([^\]]{1,20})\]\]",
        lambda match: '<tg-emoji emoji-id="' + match.group(1) + '">' +
                      s.esc(match.group(2)) + '</tg-emoji>',
        safe,
    ).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")
    safe_balance = f"{balance:.2f}"
    return safe.replace("{balance}", "<b>" + safe_balance + "</b>")


def shop_shortcut_visible():
    try:
        with s.db() as db:
            row = db.execute(
                "SELECT hidden FROM owner_button_hidden WHERE kind='shop' AND item_id='shop_all_products'"
            ).fetchone()
        return not bool(row and row[0])
    except Exception:
        return True


def all_visible_product_ids():
    groups = catalog()
    ids = [pid for category, products in groups.items()
           if shop_section_visible(category) for pid in products]
    ai_groups = ai_catalog()
    ids.extend(pid for category, products in ai_groups.items()
               if shop_section_visible(category) for pid in products)
    return list(dict.fromkeys(ids))


def stock_total(ids):
    return sum(stock(pid) for pid in ids if s.can_order(pid))


def display_groups(*, include_hidden=False):
    sections = (*CATEGORY_NAMES, *AI_SECTIONS, *STREAMING_FOLDERS)
    visible = {key for key in sections if shop_section_visible(key)}
    groups = {key: [] for key in (*sections, "direct")}
    with s.db() as db:
        hidden={r[0] for r in db.execute("SELECT pid FROM product_visibility WHERE visible=0")}
    for i, (name, _) in enumerate(MINI_PRODUCTS):
        if not include_hidden and preview_description_id(i) in hidden:
            continue
        title = name.casefold()
        choices = ()
        if re.search(r"\bapi\b", title):
            choices = ("api_keys", "claude") if "claude" in title else ("api_keys",)
        elif re.search(r"\b(?:shahid|شاهد)\b", title):
            choices = ("shahid",)
        elif re.search(r"\bosn\b", title):
            choices = ("osn",)
        elif "chatgpt" in title:
            choices = ("chatgpt", "ai_accounts")
        elif "capcut" in title:
            choices = ("capcut",)
        elif "canva" in title:
            choices = ("canva",)
        elif title.startswith(("gemini ", "grok ", "manus ", "gamma ", "granola ",
                               "bolt.new ", "replit ", "pangram ")):
            choices = ("ai_accounts",)
        category = next((key for key in choices if key in visible), "direct")
        groups[category].append(i)
    return groups


# Match by brand, never by catalogue position or section (API mixes brands).
BRAND_RULES = (
    ("claude", "claude.ai", "robot"), ("chatgpt", "chatgpt.com", "robot"),
    ("gemini", "gemini.google.com", "robot"), ("grok", "grok.com", "robot"),
    ("capcut", "capcut.com", "video"), ("canva", "canva.com", "palette"),
    ("youtube", "youtube.com", "video"), ("adobe", "adobe.com", "palette"),
    ("codex", "openai.com", "keyboard"), ("kimi", "kimi.com", "robot"),
    ("autodesk", "autodesk.com", "edit"), ("bolt.new", "bolt.new", "keyboard"),
    ("coursera", "coursera.org", "document"), ("edx", "edx.org", "document"),
    ("elevenlabs", "elevenlabs.io", "announce"), ("framer", "framer.com", "edit"),
    ("gamma", "gamma.app", "document"), ("esim", "", "language"),
    ("granola", "granola.ai", "document"), ("hama vpn", "", "shield"),
    ("hotmail", "outlook.live.com", "mail"), ("hotspot shield", "hotspotshield.com", "shield"),
    ("ilovepdf", "ilovepdf.com", "document"), ("intercom", "intercom.com", "support"),
    ("jetbrains", "jetbrains.com", "keyboard"), ("joinsecret", "joinsecret.com", "coupon"),
    ("manus", "manus.im", "robot"), ("microsoft office", "office.com", "document"),
    ("mobbin", "mobbin.com", "palette"), ("nordvpn", "nordvpn.com", "shield"),
    ("notion", "notion.so", "document"), ("osn+", "osnplus.com", "video"),
    ("pandavpn", "pandavpnpro.com", "shield"), ("pangram", "pangram.com", "search"),
    ("prime video", "primevideo.com", "video"), ("railway", "railway.com", "settings"),
    ("replit", "replit.com", "keyboard"), ("scribd", "scribd.com", "document"),
    ("shahid", "shahid.mbc.net", "video"), ("spotify", "spotify.com", "announce"),
    ("surfshark", "surfshark.com", "shield"), ("warp build", "warpbuild.com", "settings"),
    ("zoom", "zoom.us", "video"), ("runway", "runwayml.com", "video"),
)


def brand_icon(title):
    import animated_button_icons
    name = str(title).casefold()
    if "openai" in name or "codex" in name:
        name = "chatgpt"
    for brand, domain, kind in BRAND_RULES:
        if brand in name:
            key = brand.replace(" ", "_")
            return (s.ui_icon(key) or s.G.get("PRODUCTS", {}).get(key, {}).get("custom_emoji_id")
                    or animated_button_icons.CANDIDATES[kind][0])
    return None


def display_row(i, category="direct", page=0):
    name = s.ui_label(f"mini:{i}", MINI_PRODUCTS[i][0])
    return [s.btn(name, f"miniinfo:{i}:{category}:{page}", brand_icon(MINI_PRODUCTS[i][0]), style="success" if owner_stock.public(s,preview_description_id(i)) else "danger")]


def preview_description_id(index):
    # Preview order can change when the imported catalogue is refreshed.
    return 'mini_desc:' + owner_buttons.token(MINI_PRODUCTS[index][0])


def display_details(api, cid, value):
    parts = value.split(":")
    raw = parts[1]
    if not re.fullmatch(r"[0-9]{1,4}", raw) or int(raw) >= len(MINI_PRODUCTS):
        folders(api, cid); return True
    name, description = MINI_PRODUCTS[int(raw)]
    lang = s.prefs(cid)[0]
    with s.db() as db:
        override = db.execute("SELECT value FROM product_text WHERE pid=? AND field='description' AND lang=?",
                              (preview_description_id(int(raw)), lang)).fetchone()
    if override:
        description = override[0]
    text = "<b>" + s.esc(name) + "</b>"
    if description:
        text += "\n\n" + s.esc(description)
    qty=owner_stock.public(s,preview_description_id(int(raw)))
    text+='\n\n'+s.tr(cid,'🟢 متوفر · '+str(qty) if qty else '🔴 غير متوفر','🟢 Available · '+str(qty) if qty else '🔴 Out of stock')
    back = "merchant:shop"
    if len(parts) == 4 and re.fullmatch(r"[0-9]{1,4}", parts[3]):
        category, page = parts[2:]
        if category in (*FOLDER_KEYS, "all_products", "results", "available") or category in {f"{mode}~{key}" for key in FOLDER_KEYS for mode in ("results","available")}:
            back = f"merchant:section:{category}:{page}"
        elif category == "direct":
            back = "shopmore:" + page
    return s.send(api, cid, text, s.kb([[bl.nav_btn(s,cid,"nav_back",back)]]))


def shop(api, cid, page=None):
    if page is None:
        return folders(api, cid)
    return section(api, cid, "all_products", page)


def shop_settings_menu(api, cid):
    rows = [
        [s.btn("🇸🇦 تعديل نص المتجر + أيقونة متحركة", "merchant:shoptext:ar")],
        [s.btn("🇬🇧 تعديل النص الإنجليزي + أيقونة متحركة", "merchant:shoptext:en")],
        [s.btn("👁 إظهار / إخفاء أزرار الأقسام", "merchant:shopsections")],
        [s.btn("↩️ لوحة المالك", "admin")],
    ]
    return s.send(api, cid, "🛍 <b>إعداد رسالة جميع المنتجات والأقسام</b>\nعدّل النص الظاهر أعلى الأقسام، وأدرج الإيموجي المتحركة المخصصة داخل الرسالة نفسها لتظهر بجانبها، أو تحكم بظهور أزرار الأقسام.", s.kb(rows))


def shop_sections_menu(api, cid):
    rows = []
    for category in tuple(CATEGORY_NAMES) + tuple(AI_SECTIONS):
        visible = shop_section_visible(category)
        label = category_name(cid, category)
        state = "✅ ظاهر" if visible else "🙈 مخفي"
        rows.append([s.btn(f"{state} · {label}", "merchant:shopsection:" + category)])
    rows.append([s.btn("↩️ رجوع لإعدادات الرسالة", "merchant:shopsettings")])
    return s.send(api, cid, "اختر القسم لتبديل ظهور زره أسفل رسالة المتجر. الإخفاء لا يحذف القسم أو منتجاته.", s.kb(rows))


def _text_with_custom_emoji(message):
    text = message.get("text") or ""
    entities = [entity for entity in (message.get("entities") or [])
                if entity.get("type") == "custom_emoji" and entity.get("custom_emoji_id")]
    if not entities:
        return text.strip(), 0

    def char_index(utf16_offset):
        units = 0
        for index, char in enumerate(text):
            if units >= utf16_offset:
                return index
            units += len(char.encode("utf-16-le")) // 2
            if units >= utf16_offset:
                return index + 1
        return len(text)

    replacements = []
    for entity in entities[:5]:
        start_units = int(entity.get("offset", 0))
        end_units = start_units + int(entity.get("length", 0))
        left, right = char_index(start_units), char_index(end_units)
        fallback = text[left:right]
        emoji_id = str(entity["custom_emoji_id"])
        if fallback and emoji_id.isdigit():
            replacements.append((left, right, f"[[tgemoji:{emoji_id}:{fallback}]]"))
    for left, right, marker in sorted(replacements, reverse=True):
        text = text[:left] + marker + text[right:]
    return text.strip(), len(replacements)


def shop_settings_input(api, message):
    cid = message.get("chat", {}).get("id")
    if cid != s.G.get("ADMIN_ID"):
        return False
    with s.db() as db:
        row = db.execute("SELECT value FROM admin_state WHERE cid=? AND action='merchant_shop_text'", (cid,)).fetchone()
    if not row:
        return False
    raw_text = message.get("text") or ""
    if raw_text.strip().lower() in ("/cancel", "/start"):
        with s.db() as db:
            db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_shop_text'", (cid,))
        shop_settings_menu(api, cid)
        return True
    raw, icon_count = _text_with_custom_emoji(message)
    lang = row[0] if row[0] in ("ar", "en") else "ar"
    if not raw or len(raw) > 1500:
        s.send(api, cid, "أرسل نصًا من 1 إلى 1500 حرف. أدرج الإيموجي المتحركة المخصصة ضمن النص، أو أرسل /cancel للإلغاء.")
        return True
    with s.db() as db:
        db.execute("INSERT OR REPLACE INTO merchant_settings(key,value) VALUES (?,?)",
                   ("shop_intro_" + lang, raw))
        db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_shop_text'", (cid,))
    confirmation = "✅ تم حفظ نص المتجر"
    confirmation += " والأيقونة المتحركة" if icon_count else ""
    confirmation += ". استخدم {balance} لإظهار رصيد العميل تلقائيًا."
    s.send(api, cid, confirmation)
    shop_settings_menu(api, cid)
    return True


def owner_input(api, message):
    cid = message.get("chat", {}).get("id")
    if cid != s.G["ADMIN_ID"]:
        return False
    with s.db() as db:
        row = db.execute("SELECT action,value FROM admin_state WHERE cid=? AND action='merchant_links'", (cid,)).fetchone()
    if not row:
        return False
    raw = (message.get("text") or "").strip()
    if raw.startswith("/"):
        with s.db() as db:
            db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_links'", (cid,))
        return False
    from urllib.parse import urlsplit
    parts = raw.split()
    valid = len(parts) == 2
    for url in parts:
        try:
            parsed = urlsplit(url)
            valid = valid and parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password
        except ValueError:
            valid = False
    if not valid:
        s.send(api, cid, "أرسل رابط القناة ثم رابط المجموعة، كل رابط بسطر ويبدأ بـ https://")
        return True
    with s.db() as db:
        db.executemany("INSERT OR REPLACE INTO merchant_settings VALUES (?,?)",
                       [("welcome_channel_url", parts[0]), ("welcome_group_url", parts[1])])
        db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_links'", (cid,))
    shop(api, cid)
    return True


def description_draft(pid):
    name = s.name(pid, s.G["ADMIN_ID"])
    cp = s.custom_product(pid)
    category = cp[5] if cp else ""
    uses = {
        "chatgpt": ("مناسب للمحادثات والكتابة وتلخيص المحتوى.", "For conversations, writing and summarizing content."),
        "gemini": ("مناسب للمساعدة في الكتابة وتنظيم الأفكار.", "For writing assistance and organizing ideas."),
        "canva": ("مناسب لتصميم العروض والمحتوى البصري.", "For presentations and visual content."),
        "claude": ("مناسب للكتابة ومراجعة النصوص.", "For writing and reviewing text."),
        "capcut": ("مناسب لتحرير الفيديو وصناعة المحتوى.", "For video editing and content creation."),
    }
    ar, en = uses.get(category, ("منتج رقمي للاستخدام حسب الباقة المختارة.", "A digital product for use according to the selected plan."))
    return name + "\n" + ar, name + "\n" + en


def description_preview(api, cid, pid):
    if not s.custom_product(pid):
        return s.send(api, cid, "اختر منتجًا مضافًا من لوحة الإدارة.")
    ar, en = description_draft(pid)
    return s.send(api, cid, "<b>وصف مقترح للمراجعة</b>\n\n" + s.esc(ar) + "\n\n" + s.esc(en),
        s.kb([[s.btn("حفظ الوصف بالعربي والإنجليزي", "merchant:desc_save:" + pid, style="success")],
              [s.btn("رجوع", "merchant:describe")]]))


def aikeys(api, cid):
    return section(api, cid, "api_keys", 0)




FOLDER_KEYS = tuple(key for key in MINI_SECTION_ORDER if key in CATEGORY_NAMES or key == 'other') + tuple(AI_SECTIONS) + tuple(STREAMING_FOLDERS)
ALL_PAGE = 'merchant:section:all_products:0'


def folder_items():
    # Use the same membership for the picker, category pages and scoped filters.
    live = {**catalog(), **ai_catalog()}
    previews = display_groups()
    groups = {}
    for key in FOLDER_KEYS:
        if not shop_section_visible(key):
            continue
        ids = live.get(key, []) + previews.get('direct' if key == 'other' else key, [])
        if ids or key in STREAMING_FOLDERS:
            groups[key] = ids
    return groups


def mixed_items(groups):
    # Assign overlapping brand / AI entries once, before interleaving and paging.
    seen = set()
    columns = []
    for items in groups.values():
        column = []
        for pid in items:
            if pid not in seen:
                seen.add(pid)
                column.append(pid)
        if column:
            columns.append(column)
    return [pid for row in zip_longest(*columns) for pid in row if pid is not None]


def folders(api, cid):
    with s.db() as db:
        db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_product_search'", (cid,))
    cats = []
    streaming = []
    for key in folder_items():
        # Keep AI items in All products, search and stock management.
        if key in AI_SECTIONS:
            continue
        default = category_name(cid, key) if key != 'other' else s.tr(cid, 'منتجات أخرى', 'Other products')
        label = s.ui_label('section:' + key, default)
        brand = {'shahid': 'shahid', 'osn': 'osn+'}.get(key, default)
        icon = s.ui_icon('section:' + key) or brand_icon(brand)
        target = streaming if key in STREAMING_FOLDERS else cats
        target.append(s.btn(label, f'merchant:section:{key}:0', icon))
    rows = [cats[i:i+2] for i in range(0, len(cats), 2)]
    if streaming:
        rows.append(streaming)
    rows.append([s.btn(s.tr(cid, 'كل المنتجات', 'All products'), ALL_PAGE, style='primary')])
    rows.append([bl.nav_btn(s, cid, 'nav_back', 'home')])
    return s.send(api, cid, s.tr(cid, '<b>المجلدات</b>', '<b>Folders</b>'), s.kb(rows))


def _search_query(cid, text=None):
    with s.db() as db:
        db.execute('CREATE TABLE IF NOT EXISTS shop_queries(cid INTEGER PRIMARY KEY, query TEXT NOT NULL)')
        if text is not None:
            db.execute('INSERT OR REPLACE INTO shop_queries VALUES (?,?)', (cid, text))
            return text
        row = db.execute('SELECT query FROM shop_queries WHERE cid=?', (cid,)).fetchone()
        return row[0] if row else ''


def _filter_products(cid, candidates, text):
    needle = text.casefold()
    with s.db() as db:
        names = dict(db.execute('SELECT pid,name FROM admin_products'))
        translations = dict(db.execute("SELECT pid,group_concat(value,' ') FROM product_text WHERE field='name' GROUP BY pid"))
        labels = dict(db.execute('SELECT key,label FROM ui_button_labels'))
    matches = []
    for pid in candidates:
        if isinstance(pid, int):
            key = f'mini:{pid}'
            original = MINI_PRODUCTS[pid][0]
        else:
            key = 'prod:' + pid
            original = ' '.join((names.get(pid,'') or '', translations.get(pid,'') or '', pid))
        searchable = ' '.join((original, labels.get(key,'') or '', owner_buttons.display_name(key,'')))
        if needle in searchable.casefold():
            matches.append(pid)
    return matches


def _return_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS product_return_pages(
        cid INTEGER, mid INTEGER, route TEXT NOT NULL, PRIMARY KEY(cid,mid))""")


def remember_page(cid, result, category, page):
    mid = result.get('message_id') if isinstance(result, dict) else None
    if not mid:
        return
    with s.db() as db:
        _return_table(db)
        db.execute("INSERT OR REPLACE INTO product_return_pages VALUES(?,?,?)",
                   (cid,mid,f'merchant:section:{category}:{page}'))
        db.execute("""DELETE FROM product_return_pages WHERE cid=? AND mid NOT IN
            (SELECT mid FROM product_return_pages WHERE cid=? ORDER BY mid DESC LIMIT 24)""",(cid,cid))


def return_route(cid, fallback='merchant:folders'):
    import payment_execution
    mid = getattr(payment_execution.EVENT, 'message_id', None)
    with s.db() as db:
        _return_table(db)
        row = db.execute("SELECT route FROM product_return_pages WHERE cid=? AND mid=?",
                         (cid,mid)).fetchone()
    return row[0] if row else fallback


def section(api, cid, category, page=0):
    with s.db() as db:
        db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_product_search'", (cid,))
    groups = folder_items()
    mode, sep, scope = category.partition('~')
    if not sep and category in groups:
        scope = category
        mode = 'folder'
    elif mode not in ('all_products', 'available', 'results') or (
            sep and (scope not in groups or mode == 'all_products')):
        return folders(api, cid)
    candidates = groups[scope] if scope else mixed_items(groups)
    if scope:
        title = category_name(cid, 'direct' if scope == 'other' else scope)
        title = owner_buttons.display_name('section:' + scope, s.ui_label('section:' + scope, title))
    if mode == 'available':
        candidates = [pid for pid in candidates if (owner_stock.public(s,preview_description_id(pid)) if isinstance(pid,int) else stock(pid) > 0)]
        heading = s.tr(cid, '✅ المتوفر', '✅ Available')
    elif mode == 'results':
        query = _search_query(cid)
        if not query:
            return folders(api, cid)
        candidates = _filter_products(cid, candidates, query)
        heading = s.tr(cid, '🔍 نتائج البحث عن ', '🔍 Results for ') + query
    elif mode == 'folder':
        heading = title
    else:
        heading = s.tr(cid, '🛒 كل المنتجات', '🛒 All products')
    if scope and mode != 'folder':
        heading = title + ' · ' + heading

    total = len(candidates)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages-1))
    suffix = ':' + scope if scope else ''
    rows = [[bl.nav_btn(s, cid, 'nav_folders', 'merchant:folders')],
            [bl.nav_btn(s, cid, 'nav_search', 'merchant:search' + suffix)]]
    if mode != 'available':
        rows.append([bl.nav_btn(s, cid, 'nav_available', 'merchant:available' + suffix)])
    for pid in candidates[page*PAGE_SIZE:(page+1)*PAGE_SIZE]:
        if isinstance(pid, int):
            rows.append(display_row(pid, category, page))
        else:
            title = s.name(pid, cid)
            icon = brand_icon(title) or s.product_button_icon(pid, cid)
            rows.append([s.btn(title, 'item:' + pid, icon, style=product_style(pid))])

    nav = []
    prefix = 'merchant:section:' + category + ':'
    if page > 0:
        nav.append(bl.nav_btn(s, cid, 'nav_prev', prefix + str(page-1)))
    nav.append(dict(s.btn(f'{page+1}/{pages}', 'noop'), _edit_key='nav_page'))
    if page+1 < pages:
        nav.append(bl.nav_btn(s, cid, 'nav_next', prefix + str(page+1)))
    if total:
        rows.append(nav)
    if scope and mode != 'folder':
        rows.append([s.btn(title, 'merchant:section:' + scope + ':0')])
    if mode != 'all_products':
        rows.append([s.btn(s.tr(cid,'كل المنتجات','All products'), ALL_PAGE)])
    back = 'merchant:folders'
    if mode in ('available','results'):
        back = 'merchant:section:' + scope + ':0' if scope else ALL_PAGE
    rows.append([bl.nav_btn(s, cid, 'nav_back', back), bl.nav_btn(s, cid, 'nav_main', 'home')])
    count = s.tr(cid, f'({total} منتج)', f'({total} products)')
    text = '<b>' + s.esc(heading) + '\n' + count + '</b>'
    if not total:
        text += s.tr(cid, '\nلا توجد منتجات مطابقة حاليًا.', '\nNo matching products right now.')
    result = s.send(api, cid, text, s.kb(rows))
    remember_page(cid, result, category, page)
    return result


def featured(api, cid):
    pages = max(1, (len(candidates) + PAGE_SIZE - 1) // PAGE_SIZE)
    rows = []
    for category in CATEGORY_NAMES:
        if not shop_section_visible(category):
            continue
        rows.append([s.btn(category_name(cid, category), "merchant:section:" + category,
                           s.ui_icon(category), style="primary")])
    text = s.tr(cid,
        "✨ <b>المنتجات المميزة</b> — اختر القسم لعرض المنتجات والوصف والصورة.",
        "✨ <b>Featured products</b> — choose a category to see products, descriptions and images.")
    all_label = s.ui_label("shop_all_products", s.tr(cid, "🛍️ المنتجات", "🛍️ Products"))
    rows.append([s.btn(all_label, "merchant:section:all_products", s.ui_icon("shop_all_products"))])
    return s.send(api, cid, text, s.kb(rows))


def bestsellers(api, cid):
    with s.db() as db:
        sold = db.execute("""SELECT pid,COUNT(*) AS total FROM orders
            WHERE status IN ('paid','delivered') GROUP BY pid ORDER BY total DESC,pid LIMIT 8""").fetchall()
    pages = max(1, (len(candidates) + PAGE_SIZE - 1) // PAGE_SIZE)
    rows = []
    for pid, total in sold:
        if not s.product_visible(pid):
            continue
        quantity = stock(pid)
        stock_label = s.tr(cid, f"المخزون: {quantity}", f"Stock: {quantity}")
        label = f"🔥 {s.name(pid, cid)} · {unit_price(pid, cid)} · {stock_label} · {total}"
        rows.append([s.btn(label, "options:" + pid, style=product_style(pid))])
    text = s.tr(cid, "🔥 <b>الأكثر مبيعًا</b>", "🔥 <b>Best sellers</b>")
    if not rows:
        text += "\n\n" + s.tr(cid, "سيظهر الترتيب بعد اكتمال أول طلبات البيع.",
                                "Products will appear here after the first completed sales.")
    _back = "merchant:shop"
    rows.append([bl.nav_btn(s, cid, "nav_back", _back), bl.nav_btn(s, cid, "nav_main", "home")])
    rows.append([bl.nav_btn(s, cid, "nav_refresh", "merchant:shop")])
    return s.send(api, cid, text, s.kb(rows))


def faq(api, cid):
    text = s.tr(cid,
        "❓ <b>الأسئلة الشائعة</b>\n\n"
        "• يظهر المخزون بجانب اسم كل منتج ويتحدث عند إضافة مخزون أو إتمام التسليم.\n"
        "• المنتجات التي مخزونها صفر لا يمكن شراؤها.\n"
        "• بعد إضافة مخزون الحسابات أو المفاتيح من لوحة المالك، يرسل البوت بيانات المنتج تلقائيًا بعد الدفع.\n"
        "• لشحن الرصيد اختر زر الشحن، ولأي استفسار تواصل مع الدعم.",
        "❓ <b>FAQ</b>\n\n"
        "• Stock is shown next to each product and updates when inventory is added or delivered.\n"
        "• Products with zero stock cannot be purchased.\n"
        "• After the owner adds account or key inventory, the bot delivers it automatically after payment.\n"
        "• Use Top up to add balance, or contact support for help.")
    return s.send(api, cid, text, s.kb([
        [s.btn(s.tr(cid, "➕ شحن الرصيد", "➕ Top up"), "wallet:topup", style="success"),
         s.btn(s.tr(cid, "💬 الدعم", "💬 Support"), "support")],
        [s.btn(s.tr(cid, "🛍 المتجر", "🛍 Shop"), "merchant:shop")],
    ]))


def channel_target():
    _ensure_settings_schema()
    with s.db() as db:
        row = db.execute("SELECT value FROM merchant_settings WHERE key='announcement_channel'").fetchone()
    return int(row[0]) if row else None


def channel_settings(api, cid):
    selected = channel_target()
    text = ("📣 <b>قناة إعلانات المنتجات</b>\n\n" +
            ("مفعّلة للقناة: <code>" + str(selected) + "</code>" if selected else "ما فيه قناة مضافة."))
    text += "\nإذا فعّلت قناة، يعلن البوت فيها عن المنتجات الجديدة والتعبئة. لازم يكون البوت مشرفًا بصلاحية النشر."
    return s.send(api, cid, text, s.kb([
        [s.btn("➕ إضافة أو تغيير القناة", "merchant:channel_set", style="primary")],
        [s.btn("إيقاف النشر في القناة", "merchant:channel_off", style="danger")],
        [s.btn("↩️ لوحة الإدارة", "admin")],
    ]))


def channel_input(api, message):
    cid = message.get("chat", {}).get("id")
    if cid != s.G["ADMIN_ID"]:
        return False
    with s.db() as db:
        pending = db.execute("SELECT 1 FROM admin_state WHERE cid=? AND action='merchant_channel'", (cid,)).fetchone()
    if not pending:
        return False
    raw = (message.get("text") or "").strip()
    if raw.startswith("/"):
        with s.db() as db:
            db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_channel'", (cid,))
        return False
    forward = message.get("forward_origin") or {}
    chat = forward.get("chat") if forward.get("type") == "channel" else None
    target = chat.get("id") if isinstance(chat, dict) else None
    if target is None:
        raw = raw.removeprefix("https://t.me/").removeprefix("http://t.me/").strip("/")
        if re.fullmatch(r"-100[0-9]{5,17}", raw):
            target = int(raw)
        elif re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{4,31}", raw):
            target = "@" + raw.removeprefix("@")
    info = api.call("getChat", chat_id=target) if target is not None else None
    me = api.call("getMe") if isinstance(info, dict) and info.get("type") == "channel" else None
    member = api.call("getChatMember", chat_id=info["id"], user_id=me["id"]) if isinstance(me, dict) and me.get("id") else None
    if not isinstance(member, dict) or not (member.get("status") == "creator" or member.get("status") == "administrator" and member.get("can_post_messages")):
        s.send(api, cid, "تعذر التحقق من صلاحية النشر. أضف البوت مشرفًا في القناة ثم أرسل معرف القناة أو حوّل منشورًا منها.")
        return True
    with s.db() as db:
        db.execute("INSERT OR REPLACE INTO merchant_settings VALUES ('announcement_channel',?)", (str(info["id"]),))
        db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_channel'", (cid,))
    channel_settings(api, cid)
    return True


def announcements(api):
    current = []
    for group in catalog().values():
        for pid in group:
            current.append((pid, stock(pid), int(s.can_order(pid))))
    with s.db() as db:
        known = {pid: (qty, available) for pid, qty, available in db.execute("SELECT * FROM merchant_announcement_stock")}
        ready = bool(db.execute("SELECT 1 FROM merchant_settings WHERE key='announcement_initialized'").fetchone())
        db.execute("INSERT OR IGNORE INTO merchant_settings VALUES ('announcement_initialized','1')")
        db.executemany("INSERT OR REPLACE INTO merchant_announcement_stock VALUES (?,?,?)", current)
    target = channel_target()
    if not ready or target is None:
        return
    for pid, qty, available in current:
        previous_qty, previous_available = known.get(pid, (0, 0))
        if qty <= 0 or not available or (previous_available and qty <= previous_qty):
            continue
        if channel_target() != target:
            break
        data = {"pid": pid, "added": max(0, qty - previous_qty), "stock": qty, "language": s.prefs(s.G["ADMIN_ID"])[0]}
        if not product_announcements.send_card(api, target, data, language=data["language"]):
            s.send(api, s.G["ADMIN_ID"], "تعذر تأكيد نشر إعلان المنتج: " + s.esc(s.name(pid, s.G["ADMIN_ID"])))


def install(namespace):
    original_action = namespace["action"]
    original_input = namespace["handle_admin_delivery"]

    def action(api, cid, value):
        admin = cid == s.G["ADMIN_ID"]
        if value == 'noop':
            return True
        if value.startswith("miniinfo:"):
            return display_details(api, cid, value)
        if value.startswith("minilist:"):
            folders(api, cid); return True
        if re.fullmatch(r"shopmore:[0-9]{1,4}", value):
            return shop(api, cid, int(value.split(":")[1]))
        if value in ("merchant:search", "merchant:available") or value.startswith(("merchant:search:", "merchant:available:")):
            scope = value.split(":", 2)[2] if value.count(":") >= 2 else ""
            if scope and scope not in FOLDER_KEYS:
                return folders(api, cid)
            if value.split(":")[1] == "available":
                return section(api, cid, "available~" + scope if scope else "available")
            with s.db() as db:
                db.execute("INSERT OR REPLACE INTO admin_state VALUES (?,?,?)",
                           (cid, "merchant_product_search", scope))
            back = "merchant:section:" + scope + ":0" if scope else ALL_PAGE
            return s.send(api, cid,
                s.tr(cid, "أرسل اسم المنتج الذي تبحث عنه.", "Send the product name you are looking for."),
                s.kb([[s.btn(s.tr(cid, "❌ إلغاء", "❌ Cancel"), back)]]))
        if value == "merchant:shopsettings":
            if not admin:
                return
            return shop_settings_menu(api, cid)
        if value == "merchant:shopsections":
            if not admin:
                return
            return shop_sections_menu(api, cid)
        if value.startswith("merchant:shoptext:"):
            if not admin:
                return
            lang = value.split(":")[-1]
            if lang not in ("ar", "en"):
                return shop_settings_menu(api, cid)
            with s.db() as db:
                db.execute("INSERT OR REPLACE INTO admin_state VALUES (?,'merchant_shop_text',?)", (cid, lang))
            current = shop_intro_template(cid, lang)
            return s.send(api, cid, "أرسل نص رسالة المتجر. أدرج الإيموجي المتحركة المخصصة داخل النص نفسه لتظهر بجانبه. استخدم {balance} لعرض رصيد العميل، ويمكنك وضع أسطر جديدة. الحد الأقصى 1500 حرف.\n\nالنص الحالي:\n" + current + "\n\nأرسل /cancel للإلغاء.")
        if value.startswith("merchant:shopsection:"):
            if not admin:
                return
            category = value.split(":", 2)[2]
            if category not in CATEGORY_NAMES:
                return shop_sections_menu(api, cid)
            key = "shop_section_visible:" + category
            with s.db() as db:
                db.execute("INSERT OR REPLACE INTO merchant_settings(key,value) VALUES (?,?)",
                           (key, "0" if shop_section_visible(category) else "1"))
            return shop_sections_menu(api, cid)
        if value.startswith(("merchant:links", "merchant:describe", "merchant:desc_")):
            if not admin:
                return
            if value == "merchant:links":
                with s.db() as db:
                    db.execute("INSERT OR REPLACE INTO admin_state VALUES (?,'merchant_links','')", (cid,))
                return s.send(api, cid, "أرسل رابط القناة ثم رابط المجموعة، كل واحد بسطر. الروابط الحالية أمثلة مؤقتة.")
            if value == "merchant:describe":
                with s.db() as db:
                    ids = [row[0] for row in db.execute("SELECT pid FROM admin_products ORDER BY rowid DESC LIMIT 35")]
                rows = [[s.btn(s.name(pid, cid), "merchant:desc_preview:" + pid)] for pid in ids]
                return s.send(api, cid, "اختر منتجًا لتجهيز وصف مقترح. راجعه قبل الحفظ.", s.kb(rows + [[s.btn("رجوع", "admin")]]))
            pid = value.split(":", 2)[2]
            if value.startswith("merchant:desc_preview:"):
                return description_preview(api, cid, pid)
            if s.custom_product(pid):
                ar, en = description_draft(pid)
                with s.db() as db:
                    db.execute("UPDATE admin_products SET description=? WHERE pid=?", (ar, pid))
                    db.executemany("INSERT OR REPLACE INTO product_text VALUES (?,'description',?,?)",
                                   [(pid, "ar", ar), (pid, "en", en)])
                return s.send(api, cid, "تم حفظ الوصف المقترح.")
            return
        if value in ("products", "merchant:shop"):
            return shop(api, cid)
        if value in ("home", "enter_store"):
            return s.home(api, cid)
        if value == "merchant:folders":
            folders(api, cid); return True
        if value == "merchant:aikeys":
            aikeys(api, cid); return True
        if value.startswith("merchant:section:"):
            parts = value.split(":")
            page = int(parts[3]) if len(parts) > 3 and parts[3].isascii() and parts[3].isdigit() and len(parts[3]) <= 4 else 0
            return section(api, cid, parts[2], page)
        if value.startswith("product:") and (value[8:] in catalog() or not admin):
            return section(api, cid, value[8:])
        if value.startswith(("options:", "item:", "buy:")) and not admin:
            pid = value.split(":", 1)[1]
            if not any(pid in group for group in list(catalog().values()) + list(ai_catalog().values())):
                if value.startswith("buy:"):
                    return original_action(api, cid, value)
                folders(api, cid); return True
        if value.startswith(("merchant:channel", "channel:", "ad:send:group", "admin:autoad")):
            if not admin:
                return
            if value == "merchant:channel_set":
                with s.db() as db:
                    db.execute("INSERT OR REPLACE INTO admin_state VALUES (?,'merchant_channel','')", (cid,))
                return s.send(api, cid, "أرسل معرف القناة، أو رقمها الذي يبدأ بـ ‎-100، أو حوّل منشورًا منها.")
            with s.db() as db:
                db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_channel'", (cid,))
                if value == "merchant:channel_off":
                    db.execute("DELETE FROM merchant_settings WHERE key='announcement_channel'")
            if value.startswith(("channel:publish_new:", "channel:defer_new:")):
                if value.startswith("channel:defer_new:"):
                    with s.db() as db:
                        db.executemany("INSERT OR REPLACE INTO merchant_announcement_stock VALUES (?,?,?)",
                            [(pid, stock(pid), int(s.can_order(pid))) for pid in value.split(":", 2)[2].split(",") if s.custom_product(pid)])
                    return s.send(api, cid, "تم حفظ المنتجات.")
                if channel_target() is not None:
                    return s.send(api, cid, "إعلانات المنتجات تُرسل تلقائيًا للقناة المضافة عند توفر المخزون.")
                visible = {pid for group in catalog().values() for pid in group} | {pid for group in ai_catalog().values() for pid in group}
                for pid in value.split(":", 2)[2].split(",")[:5]:
                    if pid in visible:
                        qty = stock(pid)
                        product_announcements.send_card(api, cid, {"pid": pid, "added": qty, "stock": qty}, language=s.prefs(cid)[0])
            return channel_settings(api, cid)
        return original_action(api, cid, value)

    def product_search_input(api, message):
        cid = message.get("chat", {}).get("id")
        query = (message.get("text") or "").strip()
        if not cid:
            return False
        with s.db() as db:
            row = db.execute("SELECT value FROM admin_state WHERE cid=? AND action='merchant_product_search'",
                             (cid,)).fetchone()
            if not row:
                return False
            db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_product_search'", (cid,))
        if s.G.get("MENU", {}).get(owner_buttons.original_reply(query)) in ("products", "merchant:shop"):
            folders(api, cid)
            return True
        if query.startswith("/") and query != "/cancel":
            return False
        scope = row[0] if row[0] in FOLDER_KEYS else ""
        if query in ("", "/cancel", "❌ إلغاء", "❌ Cancel"):
            section(api, cid, scope or "all_products")
            return True
        _search_query(cid, query[:100])
        section(api, cid, "results~" + scope if scope else "results")
        return True

    s.catalog_search_input = product_search_input

    def message_input(api, message):
        return shop_settings_input(api, message) or owner_input(api, message) or channel_input(api, message) or original_input(api, message)

    if not getattr(s, '_pandora_home_override', False):
        s.home = shop
    s.products = shop
    namespace.update(action=action, handle_action=action,
                     show_start=s.start,
                     show_home=namespace.get('show_home', shop), show_products=shop,
                     handle_admin_delivery=message_input, tick_channel_catalog=announcements,
                     tick_auto_ads=None)


# Display-only snapshot of the Mini App names and descriptions.
MINI_PRODUCTS = [
 [
  "100$ API Claude 30days",
  "🛍️ معلومات المنتج\n━━━━━━━━━━━━━━━━\n🔑 100 دولار API كلود - 30 يومًا\n\nواجهة برمجة تطبيقات Claude API أصلية 100% (استرداد 100% إذا كانت مزيفة).\n• يعمل مع جميع التطبيقات: vscode، codex، 9router، claude code، cursor، إلخ.\n• ضمان كامل .\n• الدليل التفصيلي: \nhttps://docs.google.com/document/d/1bKvZSBqpS5eIq5EsQ45nagvH6KB1ywqjcIk7BcWkVF0/edit?tab=t.tbg84q5rs9yi\n\nيمكنك مشاهدة الفيديو في Doc (تعليم بسيط)"
 ],
 [
  "500$ API Claude - 30 days",
  "🛍️ معلومات المنتج\n━━━━━━━━━━━━━━━━\n🔑 500 دولار API كلود - 30 يومًا\n\nواجهة برمجة تطبيقات Claude API أصلية 100% (استرداد 100% إذا كانت مزيفة).\n• يعمل مع جميع التطبيقات: vscode، codex، 9router، claude code، cursor، إلخ.\n• ضمان كامل .\n• الدليل التفصيلي: \nhttps://docs.google.com/document/d/1bKvZSBqpS5eIq5EsQ45nagvH6KB1ywqjcIk7BcWkVF0/edit?tab=t.tbg84q5rs9yi\n\nيمكنك مشاهدة الفيديو في Doc (تعليم بسيط)"
 ],
 [
  "Adobe Express 12 Months",
  "✅ يتطلب حساب Adobe (جديد أو قائم).\n ✅ لا يلزم وجود وسيلة دفع.\n ✅ يمكن للمستخدمين الحاليين لـ Adobe Premium أيضًا الاسترداد (يعتمد تمديد الاشتراك على سياسة Adobe). ⚠️ إذا واجهت قيودًا إقليمية أو خطأ في عدم تطابق المنطقة، فتوصّل بشبكة VPN هندية وحاول مرة أخرى"
 ],
 [
  "Adobe Express 6M",
  "📅 المدة: 6 أشهر\n🔗 الوصول: على حسابك\n🎟 رابط ترويجي رسمي\n⛔️ لا يوجد ضمان بعد التفعيل\n✅ ضمان لمدة 5 أيام\n\n✅ مطلوب حساب Adobe (جديد أو موجود مسبقاً).\n✅ لا يلزم وجود وسيلة دفع / بطاقة (تفعيل مجاني 100%).\n✅ يمكن للمستخدمين الحاليين لـ Adobe Premium أيضاً الاستبدال — يوقف الفواتير الشهرية لمدة 6 أشهر.\n✅ يعمل على الويب + تطبيق iOS / Android باستخدام نفس تسجيل الدخول.\n✅ فتح كامل لـ Premium: Adobe Firefly Generative AI (250+ رصيد/شهر)، أكثر من 200 مليون صورة وفيديو وموسيقى من Adobe Stock، أكثر من 25,000 خط من Adobe Fonts، تخزين سحابي 100 جيجابايت.\n\n⏳ التفعيل والتعليمات:\n✅ افتح الرابط في متصفح، سجّل الدخول أو أنشئ حساباً بحساب Adobe الخاص بك، وانقر على استبدال.\n⚠️ إذا واجهت قيوداً إقليمية أو خطأ في عدم التطابق، اتصل بـ VPN إندونيسي وحاول مرة أخرى.\n⚠️ استبدال واحد لكل حساب.\n✅ بعد 6 أشهر ينتهي الخطة تلقائياً دون أي رسوم تلقائية. تبقى مشاريع التصميم وملفاتك آمنة بنسبة 100%."
 ],
 [
  "API CLAUDE - 100M Token - 3day",
  "🔑 API CLAUDE - 100 مليون رمز - 3 أيام\n\n🛡️ واجهة برمجة التطبيقات Claude API أصلية 100% (ضمان استرداد الأموال بنسبة 100% إذا لم تكن أصلية).\n⚡ متوافق بسلاسة مع جميع الأدوات وIDEs: 9router، وClaude Dev، وCursor، وVS Code، وما إلى ذلك.\n⏳ الصلاحية: 3 أيام بعد الاسترداد.\n\n📋 تعليمات الإعداد السريع:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وتحديد التطبيق المستهدف، واختيار النموذج المثالي.\n✨ تم الانتهاء من كل شيء وجاهز للتشفير!\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/16smXXteTwJYdrxTfdZlJvOkSEFkVL_6UBxoXcXZH6Gc/edit?tab=t.tbg84q5rs9yi\n\n\n⚠️ ملاحظة هامة: تبدأ فترة الصلاحية بالاحتساب بمجرد تفعيل رمز الاسترداد. يمكنك تخزين أو إعادة بيع الكود."
 ],
 [
  "API CLAUDE - 500M Token - 6day",
  "🔑 API CLAUDE - رمز 500 مليون - 6 أيام\n\n🛡️ واجهة برمجة التطبيقات Claude API أصلية 100% (ضمان استرداد الأموال بنسبة 100% إذا لم تكن أصلية).\n⚡ متوافق بسلاسة مع جميع الأدوات وIDEs: 9router، وClaude Dev، وCursor، وVS Code، وما إلى ذلك.\n⏳ الصلاحية: 6 أيام بعد الاسترداد.\n\n📋 تعليمات الإعداد السريع:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وتحديد التطبيق المستهدف، واختيار النموذج المثالي.\n✨ تم الانتهاء من كل شيء وجاهز للتشفير!\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/16smXXteTwJYdrxTfdZlJvOkSEFkVL_6UBxoXcXZH6Gc/edit?tab=t.tbg84q5rs9yi\n\n\n⚠️ ملاحظة هامة: تبدأ فترة الصلاحية بالاحتساب بمجرد تفعيل رمز الاسترداد. يمكنك تخزين أو إعادة بيع الكود."
 ],
 [
  "API CLAUDE - 50M Token - 2day",
  "🔑 API CLAUDE - 50 مليون رمز - يومين\n\n🛡️ واجهة برمجة التطبيقات Claude API أصلية 100% (ضمان استرداد الأموال بنسبة 100% إذا لم تكن أصلية).\n⚡ متوافق بسلاسة مع جميع الأدوات وIDEs: 9router، وClaude Dev، وCursor، وVS Code، وما إلى ذلك.\n⏳ الصلاحية: يومين\n\n📋 تعليمات الإعداد السريع:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وتحديد التطبيق المستهدف، واختيار النموذج المثالي.\n✨ تم الانتهاء من كل شيء وجاهز للتشفير!\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/16smXXteTwJYdrxTfdZlJvOkSEFkVL_6UBxoXcXZH6Gc/edit?tab=t.tbg84q5rs9yi\n\n\n⚠️ ملاحظة هامة: تبدأ فترة الصلاحية بالاحتساب بمجرد تفعيل رمز الاسترداد. يمكنك تخزين أو إعادة بيع الكود."
 ],
 [
  "API CLAUDE -10M Token- 1Day",
  "🔑 API CLAUDE - رمز 10 مليون - يوم واحد\n\n🛡️ واجهة برمجة التطبيقات Claude API أصلية 100% (ضمان استرداد الأموال بنسبة 100% إذا لم تكن أصلية).\n⚡ متوافق بسلاسة مع جميع الأدوات وIDEs: 9router، وClaude Dev، وCursor، وVS Code، وما إلى ذلك.\n⏳ الصلاحية: يوم واحد\n\n📋 تعليمات الإعداد السريع:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وتحديد التطبيق المستهدف، واختيار النموذج المثالي.\n✨ تم الانتهاء من كل شيء وجاهز للتشفير!\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/16smXXteTwJYdrxTfdZlJvOkSEFkVL_6UBxoXcXZH6Gc/edit?tab=t.tbg84q5rs9yi\n\n\n⚠️ ملاحظة هامة: تبدأ فترة الصلاحية بالاحتساب بمجرد تفعيل رمز الاسترداد. يمكنك تخزين أو إعادة بيع الكود."
 ],
 [
  "API CODEX - 100M Token - 3day",
  "🗝️ API ChatGPT CODEX - 100 مليون رمز - 3 أيام\n🛡️ واجهة Codex API أصلية 100% (ضمان استرداد الأموال بنسبة 100% إذا لم تكن أصلية).\n⚡ متوافق بسلاسة مع جميع الأدوات وIDEs: 9router، وCodex، وCursor، وVS Code، وما إلى ذلك.\n⏳ الصلاحية: يومين\n\n📋 تعليمات الإعداد السريع:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وتحديد التطبيق المستهدف، واختيار النموذج المثالي.\n✨ تم الانتهاء من كل شيء وجاهز للتشفير!\n🤖 النماذج المتاحة:\n  💫 gpt-6-أسترا\n  💫 gpt-6-سول\n  ⚡ gpt-5.6-لونا\n  🌍 جي بي تي-5.6-تيرا\n  ☀️ جي بي تي-5.6-سول\n📊 تحقق من رصيد الحصة وتاريخ انتهاء الصلاحية على: 🔗 \nhttps://miraiapi.com/usage/\n\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/16cKyUu_8IjzJ88IaVLtW5OvkyJDtDnMVa_foKxG5eaE/edit?tab=t.gxgg5ayizr8d\n\n\n⚠️ ملاحظة هامة: تبدأ فترة الصلاحية بالاحتساب بمجرد تفعيل رمز الاسترداد. يمكنك تخزين أو إعادة بيع الكود."
 ],
 [
  "API CODEX-10M Token-1Day",
  "🗝️ API ChatGPT CODEX - رمز 10 مليون - يوم واحد\n🛡️ واجهة Codex API أصلية 100% (ضمان استرداد الأموال بنسبة 100% إذا لم تكن أصلية).\n⚡ متوافق بسلاسة مع جميع الأدوات وIDEs: 9router، وCodex، وCursor، وVS Code، وما إلى ذلك.\n⏳ الصلاحية: يوم واحد\n\n📋 تعليمات الإعداد السريع:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وتحديد التطبيق المستهدف، واختيار النموذج المثالي.\n✨ تم الانتهاء من كل شيء وجاهز للتشفير!\n🤖 النماذج المتاحة:\n  💫 gpt-6-أسترا\n  💫 gpt-6-سول\n  ⚡ gpt-5.6-لونا\n  🌍 جي بي تي-5.6-تيرا\n  ☀️ جي بي تي-5.6-سول\n📊 تحقق من رصيد الحصة وتاريخ انتهاء الصلاحية على: 🔗 \nhttps://miraiapi.com/usage/\n\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/16cKyUu_8IjzJ88IaVLtW5OvkyJDtDnMVa_foKxG5eaE/edit?tab=t.gxgg5ayizr8d\n\n\n⚠️ ملاحظة هامة: تبدأ فترة الصلاحية بالاحتساب بمجرد تفعيل رمز الاسترداد. يمكنك تخزين أو إعادة بيع الكود."
 ],
 [
  "API CODEX-50M Token-2Day",
  "🗝️ API ChatGPT CODEX - رمز 50 مليون - يومين\n🛡️ واجهة Codex API أصلية 100% (ضمان استرداد الأموال بنسبة 100% إذا لم تكن أصلية).\n⚡ متوافق بسلاسة مع جميع الأدوات وIDEs: 9router، وCodex، وCursor، وVS Code، وما إلى ذلك.\n⏳ الصلاحية: يومين\n\n📋 تعليمات الإعداد السريع:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وتحديد التطبيق المستهدف، واختيار النموذج المثالي.\n✨ تم الانتهاء من كل شيء وجاهز للتشفير!\n🤖 النماذج المتاحة:\n  💫 gpt-6-أسترا\n  💫 gpt-6-سول\n  ⚡ gpt-5.6-لونا\n  🌍 جي بي تي-5.6-تيرا\n  ☀️ جي بي تي-5.6-سول\n📊 تحقق من رصيد الحصة وتاريخ انتهاء الصلاحية على: 🔗 \nhttps://miraiapi.com/usage/\n\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/16cKyUu_8IjzJ88IaVLtW5OvkyJDtDnMVa_foKxG5eaE/edit?tab=t.gxgg5ayizr8d\n\n\n⚠️ ملاحظة هامة: تبدأ فترة الصلاحية بالاحتساب بمجرد تفعيل رمز الاسترداد. يمكنك تخزين أو إعادة بيع الكود."
 ],
 [
  "API KIMI & DEEPSEEK - 50M Token",
  "🔒 API KIMI وDEEPSEEK - رمز 50 مليونًا - يومين\n\n🛡️ ضمان API الرسمي بنسبة 100% (استرداد 100% إذا كان مزيفًا أو غير موعود به).\n⚡️ متوافق بسلاسة مع جميع الأدوات/IDEs: 9router، Cursor، VS Code، Roo Code، Cline،...\n⏳ مدة الصلاحية: يومين\n\n📋 تعليمات التنشيط والإعداد:\n🔹 الخطوة 1: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#redeem\n لاسترداد الرمز الخاص بك (أدخل الرمز المقدم في تفاصيل طلبك).\n🔹 الخطوة 2: قم بزيارة 👉 \nhttps://miraiapi.com/usage/#config\n لتكوين مفتاح API الخاص بك، وحدد التطبيق والنموذج المناسب لاحتياجاتك.\n✨ مكتمل وجاهز للاستخدام!\n\n🌐 عنوان URL الأساسي: \nhttps://api.miraiapi.com/v1\n\n🔑 مفتاح واجهة برمجة التطبيقات: sk-...\n🤖 النماذج المتاحة:\n  🌙 كيمي-k3\n  🧠 Deepseek-v4-pro\n  ⚡️ Deepseek-v4-flash\n  🔮 qwen3.8-ماكس\n  🌊 hy3\n  🚀 glm-5.3-فلاش\n📊 تحقق من الحصة وانتهاء الصلاحية على: 🔗 \nhttps://miraiapi.com/usage/\n\n\n📖 التوثيق والدليل التفصيلي: 🔗 \nhttps://docs.google.com/document/d/1h_jEcA9xoB209mjSecvlhplun7NfOfeVBqHRSz6CpEI/edit?usp=sharing\n\n\n⚠️ ملاحظة مهمة: تبدأ فترة الصلاحية في الاحتساب فقط بمجرد استرداد الرمز. يمكنك تخزين الرمز لاستخدامه أو إعادة بيعه خلال مدة تصل إلى 30 يومًا."
 ],
 [
  "Autodesk Admin 3000 invite",
  "لوحة إدارة أوتوديسك 3000 دعوة (3 سنوات)\nالتنسيق: البريد الإلكتروني (gmail)|gmailPassword|autodeskPassword\nقم بتسجيل الدخول إلى Gmail ثم قم بتسجيل الدخول إلى Autodesk\nالخطوة 1: قم بتسجيل الدخول إلى حساب أوتوديسك الخاص بك\nقم بتسجيل الدخول باستخدام البريد الإلكتروني وكلمة المرور المؤسسيين المقدمين:\n🔗 \nhttps://manage.autodesk.com\n (\nhttps://manage.autodesk.com/\n)\n\nالخطوة 2: تأمين حسابك (تغيير البريد الإلكتروني وكلمة المرور)\n\nقم بتحديث بيانات اعتماد تسجيل الدخول الخاصة بك إلى بريدك الإلكتروني الشخصي وقم بتعيين كلمة مرور جديدة هنا:\n🔗 \nhttps://profile.autodesk.com/security\n\n\nالخطوة 3: تنشيط البرنامج وإضافة المنتجات إلى خطتك\n\nتصفح الكتالوج واحصل على إمكانية الوصول إلى منتجات Autodesk التي تحتاجها (AutoCAD، Revit، 3ds Max، وما إلى ذلك):\n🔗 \nhttps://www.autodesk.com/education/edu-software/overview\n\n\nالخطوة 4: إدارة ودعوة أعضاء الفريق / المستخدمين\n\nقم بتعيين مقاعد البرامج ودعوة المستخدمين أو أعضاء الفريق من لوحة الإدارة الخاصة بك:\n🔗 \nhttps://manage.autodesk.com/uma/user-list/users\n\n\nالخطوة 5: التحقق من حالة الترخيص والاشتراك\n\nعرض صلاحية الترخيص التعليمي وتفاصيل الخطة في أي وقت:\n🔗 \nhttps://manage.autodesk.com/billing/subscription-management\n\n\n💡 نصائح: حافظ على بيانات اعتماد تسجيل الدخول الخاصة بك آمنة وتأكد من تغيير البريد الإلكتروني الافتراضي فور تسجيل الدخول لأول مرة.\n💡الحساب مستقر جداً ولا يوجد به أي مشاكل\n💡ضمان تسجيل الدخول."
 ],
 [
  "Autodesk Panel | 250Users",
  "الوصف:\n🚀 لوحة إدارة أوتوديسك | 250 دعوة للمستخدم\n\n📌 تفاصيل الحزمة\n🔹 الوصول إلى لوحة تحكم مسؤول أوتوديسك\n🔹 دعوة ما يصل إلى 250 مستخدمًا\n🔹 مدة الوصول: 1 سنة\n🔹 تم توفير بيانات اعتماد تسجيل الدخول الكاملة\n🔹 يشمل ضمان تسجيل الدخول 🛡️\n\n✉️ تنسيق التسليم\nالتوقعات | كلمة المرور التوقعات | كلمة مرور أوتوديسك \n\n━━━━━━━━━━━━━━\n⚡️ دليل الإعداد والاستخدام\n\n1️⃣ الوصول إلى حساب Autodesk الخاص بك\nقم بتسجيل الدخول باستخدام بيانات الاعتماد المقدمة مع طلبك:\n🔗 \nhttps://manage.autodesk.com\n\n\n2️⃣ تحديث أمان الحساب 🔒\nبعد تسجيل الدخول، يوصى بتحديث البريد الإلكتروني/كلمة المرور بتفاصيلك الخاصة:\n🔗 \nhttps://profile.autodesk.com/security\n\n\n3️⃣ الوصول إلى برنامج أوتوديسك 💻\nاستخدم منتجات Autodesk المؤهلة بما في ذلك:\nأوتوكاد • ريفيت • مايا • 3ds ماكس • المدنية 3D وأكثر\n🔗 \nhttps://www.autodesk.com/education/edu-software/overview\n\n\n4️⃣ دعوة وإدارة الأعضاء \n🤝\nأضف مستخدمين وقم بإدارة دعواتك مباشرة من خلال لوحة الإدارة:\n🔗 \nhttps://manage.autodesk.com/uma/user-list/users\n\n\n5️⃣ معلومات الترخيص والاشتراك ✍️\nتحقق من اشتراكك الحالي وتفاصيل الترخيص هنا:\n🔗 \nhttps://manage.autodesk.com/billing/subscription-management\n\n\n━━━━━━━━━━━━━━\n\n⚠️ يرجى ملاحظة\n• قم بتأمين الحساب عن طريق تحديث بيانات الاعتماد الافتراضية بعد استلامها.\n• لا تشارك أبدًا معلومات تسجيل الدخول الخاصة بك مع مستخدمين غير مصرح لهم.\n• ✅ يتم تضمين ضمان تسجيل الدخول.\n\n✨ لوحة إدارة Autodesk — إدارة بسيطة، تصل إلى 250 دعوة."
 ],
 [
  "Bolt.new Pro 3 Months Coupon - FW",
  "⚡ Bolt.new برو — 3 أشهر\n\n🚀 تطوير مواقع وتطبيقات مدعوم بالذكاء الاصطناعي\n\n🔷 10 ملايين توكن / شهر\n🔷 تراكم التوكنات\n🔹 سعة قاعدة بيانات موسعة\n🔹 دعم النطاقات المخصصة\n🔷 بدون علامة بولت التجارية\n🔷 الوصول إلى أحدث نماذج الذكاء الاصطناعي\n🔷 دعم الموصلات و MCP\n🔷 أدوات تحسين محركات البحث\n🔷 تطوير تطبيقات كاملة\n🔷 برمجة وبناء مدعوم بالذكاء الاصطناعي\n\n🎟️ التسليم: رمز قسيمة"
 ],
 [
  "Capcut Pro 1 Month FW",
  "التنسيق: البريد الإلكتروني | الحد الأقصى لكلمة المرور| البريد الإلكتروني كلمة المرور\n-حساب Pro Team خاص كامل لمدة 30 يومًا.\n-الحد الأقصى 2 جهاز مع الضمان الكامل .\n-حساب مستقر كامل 30 يوما.\n-قم بتسجيل الدخول إلى تطبيق الهاتف المحمول أولاً بجوار الكمبيوتر المحمول (تطبيق سطح المكتب وليس الويب) عبر رمز الاستجابة السريعة."
 ],
 [
  "Chatgpt GO 3 months",
  ""
 ],
 [
  "ChatGPT Business — 1 Official Seat 🚀",
  "مقعد رسمي في ChatGPT Business — مقعد خاص واحد يُفعّل على بريدك الإلكتروني الشخصي بخصوصية تامة. ماذا ستحصل عليه: - مقعد رسمي في ChatGPT Business (مقعد واحد) - مراسلات غير محدودة مع GPT-5.4 و GPT-5.4 Thinking، بالإضافة إلى الوصول إلى GPT-5.4 Pro - إنشاء صور أسرع، بحث عميق (Deep Research)، وضع الوكيل (Agent Mode)، و Codex و Sora - إرسال الدعوة تلقائياً بعد إتمام الدفع - ضمان شامل لمدة 28-29 يوماً طريقة التفعيل: 1. أكمل الطلب وأدخل البريد الإلكتروني لحسابك في ChatGPT 2. ستصلك الدعوة تلقائياً عبر البريد الإلكتروني، عادةً خلال أقل من دقيقة 3. افتح الرسالة القادمة من OpenAI (تفقّد مجلد الرسائل غير المرغوب فيها)، اقبل الدعوة وسجّل الدخول بنفس البريد الإلكتروني 4. داخل ChatGPT، افتح قائمة تبديل الحسابات واختر مساحة العمل الخاصة بالبزنس (Business workspace)"
 ],
 [
  "Chatgpt Plus Pix - NW",
  "📌 حساب GPT Plus (PIX) — الشروط\n\n⏱ دعم تسجيل الدخول: 10 دقائق فقط\n\n📹 يجب أن يبدأ تسجيل الشاشة قبل أول تسجيل دخول وأن يعرض عملية تسجيل الدخول الكاملة + أي خطأ في OTP/2FA/كلمة المرور.\n\n❌ لا يوجد تسجيل = لا يوجد دعم/استبدال\n❌ قد لا يتم قبول لقطات الشاشة\n❌ بعد 20 دقيقة، قد يتم رفض الدعم\n\n📧 لا يتم توفير الوصول إلى البريد الإلكتروني.\n\n⚠️ قد لا يكون من الممكن تغيير كلمة المرور بدون وصول إلى البريد الإلكتروني.\n\n📩 إذا كان متاحاً، يمكنك تغيير بريد الإلكتروني للحساب بعد 24 ساعة. هذا ليس مضموناً.\n\n🔐 قم بتغيير المصادقة الثنائية (2FA) فوراً بعد تسجيل الدخول في نفس الجلسة.\n\n⚠️ لا تسجل الخروج قبل تغيير المصادقة الثنائية (2FA).\nإذا تم تسجيل خروجك وطلب GPT رمز تحقق عبر البريد الإلكتروني، فقد لا يكون الدعم ممكناً.\n\n⚠️ تحقق من الحساب قبل تغيير أي شيء.\n\n🛠 يتم فحص الحسابات يدوياً قبل الرفع.\n\n❌ لا يوجد استبدال بعد تسجيل الدخول الناجح إذا أصبح الحساب محذوفاً، معطلاً، معلقاً، غير مفعّل، مقيداً، أو غير قابل للوصول.\n\n⚠️ قد تتطلب بعض الحسابات رمز OTP عبر البريد الإلكتروني/Gmail لاحقاً. لن يتم توفير الوصول إلى البريد الإلكتروني الأصلي.\n\n🚫 لا يوجد ضمان لأدوات Codex / Codex Rotation.\n\n⚠️ استخدم الحساب على مسؤوليتك الخاصة.\n\n✅ الشراء يعني أنك توافق على جميع الشروط."
 ],
 [
  "Codex Verify Phone",
  "يجب تحديد رقم هاتف Vinaphone\n\n🎁 كيفية الحصول على الرمز الخاص بك:\n\n1. افتح الخدمة التي تريد التحقق منها وانتقل إلى الخطوة التي تطلب فيها رقم الهاتف.\n2. افتح الرابط ← اضغط على \"احصل\" ← انسخ رقم الهاتف.\n3. الصق الرقم في الخدمة ثم اضغط على \"إرسال الرمز\".\n4. أبقِ الصفحة مفتوحة؛ سيظهر الرمز تلقائيًا → انسخه وأدخله في الخدمة.\n\nيمكن لكل رابط أن يتلقى رمزًا واحدًا فقط. إذا قمت بإغلاق الصفحة عن طريق الخطأ، فما عليك سوى فتح الرابط مرة أخرى لرؤية الرمز الخاص بك.\nملاحظة: الرقم مؤجر لمرة واحدة ولا يمكن استخدامه إلا مرة واحدة."
 ],
 [
  "Coursera Premium 12M - NW",
  "• وصول Org+ مميز\n• جميع الدورات والشهادات\n• استخدم read.tmailmmo.qzz.io/get2fa للحصول على رموز المصادقة الثنائية\n• لا يوجد ضمان\n• خطة مميزة، وليست Plus"
 ],
 [
  "edX Premium 12Months",
  "✨ ما هو مشمول\n\n✔️ 12 شهرًا من الوصول المميز\n☺️ بديل عن كورسيرا\n📩 حساب جاهز للاستخدام\n🔑 البريد الإلكتروني وكلمة المرور مباشرة\n🌐 تعلم من هارفارد، MIT وأفضل الجامعات\n🔖 الوصول إلى آلاف الدورات\n🏅 مؤهل للحصول على شهادات موثقة\n💼 رائع للطلاب والمهنيين\n✅ الصلاحية: 12 شهرًا\n🛡 ضمان كامل\n\n📌 مهم\n\n➡️ حساب جاهز مع توفير بيانات تسجيل الدخول.\nالصيغة:\nبريد outlook | كلمة مرور outlook | كلمة مرور edx\n➡️ سجّل الدخول باستخدام البريد الإلكتروني وكلمة المرور المقدمة.\n➡️ غيّر كلمة المرور بعد تسجيل الدخول الأول.\n➡️ ابدأ التعلم فورًا.\nلا تغير البريد الإلكتروني وإلا ستفقد الضمان. 🛘\nيرجى ملاحظة أنه يجب عليك التحرك بسرعة لتأكيد اشتراكك للعام القادم - لديك 30 يومًا فقط لتأمين رحلتك من خلال تفعيل اشتراكك، والتسجيل في دورة، وإكمال 30 دقيقة على الأقل من التعلم. كن مستعدًا لتعزيز مجموعة مهاراتك وتبني قدرات جديدة مطلوبة بشدة!"
 ],
 [
  "ElevenLabs API 131K Credit",
  "💎 الوصف:\n🔥Vibi.Pro\nvibi.pro هي أداة لتوليد الصوت عبر الإنترنت تعمل بالذكاء الاصطناعي وهي شريك رسمي لـ ElevenLabs وMiniMax.\n\n💎 التزام VIBI تجاهك\n✅ نماذج الذكاء الاصطناعي الرسمية - الوصول المباشر إلى النماذج الصوتية من ElevenLabs وMiniMax. لا توجد نماذج مزيفة ولا نسخ منخفضة الجودة.\n✅ أكثر من 10000 صوت متعدد اللغات - مكتبة صوتية متنوعة بلغات وأنماط متعددة، توفر نتائج طبيعية وعالية الجودة لمختلف احتياجات إنشاء المحتوى.\n✅ لا تنتهي صلاحية الاعتمادات الشهرية – أنت تدفع فقط مقابل ما تستخدمه. سيتم حفظ أي أرصدة متبقية في حسابك ويمكن استخدامها في أي وقت دون انتهاء صلاحيتها في نهاية الشهر.\n✅ حماية الائتمان طوال الاستخدام – تتم حماية أرصدتك طوال الوقت الذي تقضيه في استخدام الخدمة، مما يمنحك راحة البال الكاملة عند شراء VIBI وتجربتها.\n\n🛡️ سياسة الضمان\nتوفر VIBI الدعم والمساعدة الشاملين في الحالات التالية:\n• لا يمكن تفعيل رمز التفعيل الخاص بك.\n• عدد الاعتمادات المضافة إلى حسابك غير صحيح.\n• تحدث مشكلات فنية بسبب نظام VIBI.\nسيقوم فريق الدعم لدينا بتقديم المساعدة وحل أي مشكلات متعلقة بالنظام طوال فترة استخدامك للخدمة.\n\n⚠️ ملاحظات هامة\n• يمكن استخدام كل رمز تفعيل مرة واحدة فقط.\n• يرجى التأكد من تسجيل الدخول إلى الحساب الصحيح قبل إدخال الرمز.\n• بمجرد تفعيل رمز التفعيل، لا يمكن استرداده أو تحويله أو نقله إلى حساب آخر.\n\n🌐 استخدم في: Vibi.pro"
 ],
 [
  "Framer Pro 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "Gamma Pro 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "Gemini AI PLUS 12M (Card Required 💳)",
  "اشتراك Gemini AI PLUS 12M (Card Required 💳) لمدة 12 شهراً يساعدك على البحث والكتابة والبرمجة والعمل على مستنداتك مع خدمات Google. تسليم رقمي فوري بعد الدفع، وتصلك بيانات التفعيل في طلبك، مع ضمان يشمل مدة الاشتراك كاملة (12 شهراً)."
 ],
 [
  "Gemini plus 6M (NO Card 💳)",
  "اشتراك Gemini plus 6M (NO Card 💳) لمدة 6 أشهر يساعدك على البحث والكتابة والبرمجة والعمل على مستنداتك مع خدمات Google. تصلك دعوة التفعيل فوراً لتفعيلها على حسابك، مع ضمان يشمل مدة الاشتراك كاملة (6 أشهر)."
 ],
 [
  "Global 1GB eSIM (30 Days)",
  "🔥 عرض خاص للموزع – لفترة محدودة فقط! 🔥\n\n​عزز هوامش ربحك من خلال شرائح eSIM العالمية ذات الطلب المرتفع وبسعر الجملة الذي لا يهزم.\n\n📦 تفاصيل الخطة:\n• البيانات: 1 جيجابايت\n• الصلاحية: 30 يومًا (شهر واحد)\n• التغطية: في جميع أنحاء العالم - وجهات دول مجلس التعاون الخليجي وأوروبا والعالم (باستثناء عمان)\n• التسليم: التسليم الرقمي الفوري\n\n📲 طريقة الاستلام والتفعيل:\nسوف تتلقى على الفور رابط LPA:\n• افتح الرابط لعرض رمز الاستجابة السريعة الجاهز للمسح الضوئي\n• أو انسخ رمز LPA وأدخله يدويًا\n\n​⚠️ ملاحظات هامة:\n• يجب تمكين تجوال البيانات في إعدادات جهازك حتى يعمل الوصول إلى الإنترنت.\n• غير مدعوم في عمان.\n• يتطلب جهازًا غير مقفل ومتوافق مع eSIM."
 ],
 [
  "Granola Business 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "Granola Premium 4 Months - FW",
  "🎙️ جرانولا بريميوم — 4 أشهر\n\n✨ مساعد اجتماعات بالذكاء الاصطناعي وملاحظات ذكية\n\n🔷 ملاحظات اجتماعات مدعومة بالذكاء الاصطناعي\n🔷 نقل تلقائي للاجتماعات\n🔷 ملخصات اجتماعات بالذكاء الاصطناعي\n🔷 عناصر العمل والنقاط الرئيسية\n🔷 البحث والاستدعاء للاجتماعات\n🔷 دردشة بالذكاء الاصطناعي مع ملاحظات الاجتماعات\n🔷 تصدير ومشاركة الملاحظات\n🔷 التكامل مع منصات الاجتماعات\n🔷 ميزات الذكاء الاصطناعي المميزة\n\n🎟️ التسليم: رمز قسيمة"
 ],
 [
  "Grok Plus 1 Month (Private)",
  "التنسيق: البريد الإلكتروني | كلمة المرور\n\n🤖 ميزات الذكاء الاصطناعي: دردشة Grok، الصوت، Imagine (توليد الصور)، Build، دعم Grok API، والمزيد...\n🔒 خصوصية 100%: حساب خاص؛ تظل جميع مطالباتك وبياناتك آمنة.\n⚡ التسليم: تفعيل سريع؛ يتضمن ضمان استبدال 1 مقابل 1 لمدة 7 أيام (ملاحظة: لا يغطي مشكلات تسجيل الدخول إلى Cursor).\n\n⚠️ إرشادات استخدام مهمة:\n• يمكنك تغيير كلمة المرور فقط.\n• يجب أن تظل جميع المعلومات الأخرى دون تغيير (لا تقم بتغيير البريد الإلكتروني، اسم المستخدم، حساب X/Twitter المرتبط، إلخ) لضمان بقاء الحساب فعالاً.\n• توصية: احتفظ بجميع الإعدادات الافتراضية كما هي لضمان عمل الحساب بشكل مثالي وموثوق.\n• المساعدة متاحة إذا واجهت أخطاء أثناء إنشاء صور أو فيديوهات طبيعية (يرجى مراسلة المسؤول مباشرة)."
 ],
 [
  "hama vpn 2 year",
  "العربية:\nيعمل على الكمبيوتر وأندرويد فقط، لا يدعم آيفون.\n\nEnglish:\nWorks on PC and Android only, not supported on iPhone."
 ],
 [
  "Hotmail - Outlook Mail | NW",
  "🗒 Format: Email | Password | Refresh Token | Client ID\n\n⚠️ Note: We do not access accounts after they are sold. Please manage your security yourself."
 ],
 [
  "Hotspot Shield Premium Account 7 Days",
  "احصل على اشتراك Hotspot Shield Premium لمدة سارية 7 أيام.\n\nالمزايا والفوائد الرئيسية:\n\n✅ مدة الاشتراك: 7 أيام.\n\n✅ حساب واحد – مستخدم واحد: يتم توفير كل حساب لعميل واحد فقط، مما يضمن وصولاً فردياً دون مشاركة.\n\n✅ استخدام خاص: يُخصص حسابك حصرياً لك للاستخدام المستقل.\n\n✅ دعم كلمة المرور: إذا واجهت أي مشاكل تتعلق بكلمة المرور، تواصل معنا. سنسعى جاهدين لحلها.\n\n✅ الدعم الفني: إذا واجهت أي مشاكل أثناء استخدام VPN، أخبرنا بذلك. سنبذل كل جهد ممكن لمساعدتك في إيجاد حل.\n\nدعم العملاء:\n\nرضاك هو أولويتنا. إذا واجهت أي مشاكل خلال فترة الاشتراك، لا تتردد في التواصل معنا. سنسعى جاهدين لتقديم المساعدة بأسرع وقت ممكن.\n\nشكراً لاختيارك خدمتنا! ❤️"
 ],
 [
  "iLovePdf Premium 12 Months",
  "🔽 وصول كامل إلى جميع أدوات iLovePDF\n🔽 معالجة غير محدودة للمستندات\n🔽 إمكانية الوصول عبر الويب، والهواتف المحمولة، وأجهزة الكمبيوتر\n🔽 التوقيعات الرقمية\n🔽 تجربة خالية من الإعلانات\n🔽 معالجة الملفات الإقليمية\n🔽 2000 رصيد ذكاء اصطناعي\n✅ سيتم تزويدك بالبريد الإلكتروني وكلمة المرور الخاصين بـ iLovePDF\nتعليمات التسليم:\n⚡️ سجّل الدخول إلى موقع iLovePDF الإلكتروني باستخدام البريد الإلكتروني وكلمة المرور المُعطاة، ثم غيّر كلمة مرور حسابك."
 ],
 [
  "Intercom Advance 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "JetBrains Edu Pack 12m",
  "💻 حزمة JetBrains للطلاب — ترخيص قانوني وأصلي\nالتنسيق: Outlook|outlookPass|jetbeansPass\nالتنسيق الثاني:\nبريد jetbrain|كلمة مرور jetbrain|رمز الاسترداد 2FA\n\nيمكن وضع رمز الاسترداد 2FA في أي موقع مثل 2fa.cn\n🔐 حساب خاص\n📅 ترخيص لمدة عام واحد - قابل للتمديد مرة أخرى (تنتهي صلاحيته في أغسطس 2027 تقريبًا)\n🚀 يتضمن 18 منتجًا مميزًا\n🖥️ يعمل على أنظمة التشغيل Windows وmacOS وLinux\n🎓 رخصة الطالب\nتعليمات التسليم:\nقم بتسجيل الدخول إلى Jetbrain باستخدام بطاقة البريد الإلكتروني المعطاة للوصول إلى البريد نفسه"
 ],
 [
  "JoinSecret Premium 6 Months - FW",
  "🎁 انضم إلى JoinSecret Premium — 6 أشهر\n\n✨ افتح صفقات برمجيات حصرية ومزايا الشركات الناشئة\n\n🔷 الوصول إلى الصفقات المميزة\n🔷 خصومات وعروض حصرية لخدمات SaaS\n🔷 صفقات أدوات الذكاء الاصطناعي والبرمجيات\n🔷 أرصدة ومزايا للشركات الناشئة\n🔷 صفقات على أدوات التطوير\n🔷 عروض برمجيات الإنتاجية والأعمال\n🔷 الوصول إلى السوق المميزة\n🔷 حساب على بريدك الإلكتروني\n\n📩 التسليم: على بريدك الإلكتروني"
 ],
 [
  "Manus Pro 12m Coupon FW",
  "⚡ 4000 رصيد شهرياً\n⚡ المدة: 12 شهراً\n⚡ كود القسيمة الرسمي\n🛡 ضمان كامل\n⚡ على حسابك\n\n⚠️ يرجى ملاحظة أنه يجب استبدال الكود خلال 7 أيام من تاريخ الشراء. قد تنتهي صلاحية الأكواد غير المستخدمة خلال هذه الفترة وقد لا تكون مؤهلة بعد ذلك للدعم أو الاستبدال.\n\n💡 دليل سريع\n✍️ تعليمات مهمة:\n\nكيفية تفعيل خطة Manus Pro السنوية:\n\n1️⃣ سجل الدخول إلى حساب Manus الخاص بك\n2️⃣ اختر خطة Manus Pro السنوية\n3️⃣ أدخل كود القسيمة\n أكمل عملية الدفع باستخدام بطاقتك أو أي بطاقة افتراضية"
 ],
 [
  "Microsoft Office 365 Plus 1 year",
  "Microsoft Office 365 Plus – اشتراك لمدة شهر + 11 شهر (هدية).\n\nما هو مدرج:\n• مايكروسوفت وورد\n• مايكروسوفت اكسل\n• مايكروسوفت باور بوينت\n• مايكروسوفت ون نوت\n• نماذج مايكروسوفت\n\nتفاصيل المنتج:\n• مدة الاشتراك: شهر + 11 شهر (هدية)\n• الأجهزة المدعومة: ما يصل إلى 5 أجهزة كمبيوتر تعمل بنظام Windows\n• التسليم: التسليم الرقمي الفوري بعد الدفع\n\nتسليم الحساب:\nبعد تأكيد الدفع، ستتلقى حسابك بالتنسيق التالي:\n\nالبريد الإلكتروني: كلمة المرور"
 ],
 [
  "Mobbin Team (10 seats) 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "NordVPN Premium Account 30 Days",
  "احصل على NordVPN Premium مع صلاحية اشتراك لمدة 30 يوماً (شهر واحد).\n\nالمزايا والفوائد الرئيسية:\n\n✅ مدة الاشتراك: 30 يوماً (شهر واحد).\n\n✅ حساب واحد – مستخدم واحد: يُقدَّم كل حساب لعميل واحد فقط. لا يُسمح بالمشاركة مع مستخدمين آخرين.\n\n✅ استخدام خاص: يُسند كل حساب إلى مستخدم فردي للاستخدام المستقل.\n\n✅ دعم كلمة المرور: إذا واجهت أي مشاكل تتعلق بكلمة المرور، تواصل معنا. سنبذل قصارى جهدنا لحلها.\n\n✅ الدعم الفني: إذا واجهت أي مشاكل أثناء استخدام VPN، أخبرنا بذلك. سنبذل كل جهد ممكن لتوفير حل.\n\nدعم العملاء:\n\nرضا العملاء هو أولويتنا. إذا واجهت أي مشاكل خلال فترة اشتراكك، لا تتردد في التواصل معنا. سنسعى جاهدين لمساعدتك بأسرع وقت ممكن.\n\nشكراً لاختيارك خدمتنا! ❤️"
 ],
 [
  "Notion Business 3M",
  "⚡️ تسليم القسيمة فوريًا\n✔️ 400 رصيد شهريًا\n🚫 لا يوجد ضمان بعد التفعيل\n\n⚠️ مطلوب بطاقة للتفعيل"
 ],
 [
  "Osn+ 5 Months Full HD - FW",
  "حساب كامل شخصي \nضمان كامل مده\nللحصول علي رمز otp\nOtp-lara.live"
 ],
 [
  "PandaVPN Premium Account 3 Days",
  "احصل على وصول إلى PandaVPN مميز مع صلاحية اشتراك لمدة 3 أيام.\n\nالمزايا والفوائد الرئيسية:\n\n✅ مدة الاشتراك: 3 أيام.\n\n✅ حساب واحد – مستخدم واحد: يتم توفير كل حساب لعميل واحد فقط. لا يتم مشاركة الحساب مع مستخدمين آخرين.\n\n✅ استخدام خاص: يُسند كل حساب إلى مستخدم فردي للاستخدام المستقل.\n\n✅ دعم كلمة المرور: إذا واجهت أي مشاكل تتعلق بكلمة المرور، تواصل معنا. سنسعى جاهدين لحلها.\n\n✅ دعم تقني: إذا واجهت أي مشاكل أثناء استخدام VPN، أخبرنا بذلك. سنبذل كل جهد ممكن لتوفير حل.\n\nدعم العملاء:\n\nرضا العملاء هو أولويتنا. إذا واجهت أي مشاكل خلال فترة اشتراكك، لا تتردد في التواصل معنا. سنسعى جاهدين لمساعدتك بأسرع وقت ممكن.\n\nشكراً لاختيارك خدمتنا! ❤️"
 ],
 [
  "Pangram Professional 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "Prime Video 6 Months",
  "⏳ المدة: 180 يومًا\n\nحسابات خاصة كاملة \n\n بعد تلقي تفاصيل حسابك، يمكنك البدء في مشاهدة Amazon Prime Video فورًا على جهازك المفضل.\n\nالقواعد الهامة والضمان:\nلا تقم بتغيير كلمة مرور الحساب قبل مرور 24 ساعة.\n\nلا تحاول استئجار أو شراء أي شيء ولا تقم بأي محاولة شراء بهذا\n القاعدة الأكثر أهمية\n\nتجنب عمليات تسجيل الدخول/الخروج المفرطة أو الأنشطة المشبوهة.  \n\nالضمان حتى تسجيل الدخول"
 ],
 [
  "Railway Hobby 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "Replit Core 1 Month",
  "Replit Core لمدة شهر\nقد تجد فه اشتراك سوف ينتهي خلال 6 ايام او 4\nحساب مستقر ⚡\nضمان لمدة 3 أيام 🔥\nنماذج Claude + GPT 🔥\nالسعر الأصلي 20$ 💵\n\nالصيغة: البريد الإلكتروني|كلمة المرور\n\nجميع تفاصيل الخطة هنا 👇\n\nhttps://replit.com/pricing"
 ],
 [
  "Replit Pro 1 Month - FW",
  "💻 Replit Pro — شهر واحد\n🚀 برمجة وتطوير تطبيقات مدعوم بالذكاء الاصطناعي\n\n🔷 100 دولار شهرياً من الرصيد\n🔷 10 وكلاء متوازيين\n🔷 الوصول إلى نماذج ذكاء اصطناعي قوية\n🔷 وضع التوربو\n🔷 دعم مميز\n🔷 حتى 15 مشاركاً\n🔷 تحويل الرصيد\n🔷 تراجع قاعدة البيانات حتى 28 يوماً\n🔷 مساحات عمل غير محدودة\n🔷 ميزات متقدمة لوكلاء الذكاء الاصطناعي"
 ],
 [
  "SCRIBD PREMIUM 1M FW",
  "حساب خاص كامل \n\nالوصول الكامل إلى بريد Outlook\n\nتسجيل الدخول بالبريد الإلكتروني/كلمة المرور\n\nالخطة الشهرية المميزة"
 ],
 [
  "Shahid VIP 6 Months",
  "Shahid VIP (الهاتف المحمول والكمبيوتر الشخصي) – اشتراك لمدة 6 أشهر تقريبًا\n\nاسم الطائرة هو \"Shahid VIP Mobile\".\n\nالمواصفات والميزات الرئيسية\n * توافق الجهاز: \nبدقة للهواتف الذكية والأجهزة اللوحية وأجهزة الكمبيوتر (متصفح الويب / التطبيق).\n\n لا يدعم أجهزة التلفاز أو أجهزة التلفاز الذكية أو Apple TV أو صناديق Android TV.\n\n * نوع الحساب:\n خاص ومخصص بنسبة 100% (غير مشترك وغير مخترق).\n\n * الملكية الكاملة:\n تتلقى بيانات اعتماد كاملة ويمكنك تحديث كلمة المرور وربط رقم هاتفك الشخصي.\n\n * الوصول العالمي: \nيعمل في جميع أنحاء العالم دون الحاجة إلى VPN.\n\n * تاريخ انتهاء الصلاحية:\nالاشتراك نشط حتى 24 مايو 2027.\n**@rover.info\nالوصول إلى هذا البريد من هذا الموقع: tempmail.plus \n\n***@mail.toolz.ovh\nالوصول إلى هذا البريد من هذا الموقع: cleantempmail.com\nالضمان : لا يوجد ضمان (ولكن جميع الحسابات إسطبلات لا توجد مشكلة منذ 5 أشهر)"
 ],
 [
  "Slot Canva Edu Pro 1 Year",
  "Canva Edu ضمان كامل\n\nالنوع: يعتمد على الدعوة (مطلوب البريد الإلكتروني)\n\n 📧 للشراء، سيُطلب منك تقديم عنوان بريدك الإلكتروني. سيقوم المسؤول بدعوتك يدويًا."
 ],
 [
  "Spotify 3 months premium - NW",
  "حساب كامل \nبدون صمان"
 ],
 [
  "Surfshark VPN 2M (CDK)",
  "أي جهاز IOS/Android/MAC\n\nافتح تطبيق سورف شارك\n\nانقر فوق تسجيل الدخول بجهاز آخر\n\nانسخ الرمز\n\nانسخ الرمز الترويجي الذي اشتريته وأرسل رمز SURFHARK الخاص بك \n\n\nhttps://safesurf.store\n\n\n⚠️لا تغلق تطبيقك أو إذا واجهت مشكلة في تغيير التعليمات البرمجية، فما عليك سوى الرمز باستخدام جهاز آخر أو تقسيم الشاشة\n\nيمكنك التحقق من حالتك مع المرجع \n\nلن يتم تحصيل رسوم التنشيط المرفوضة من الرمز الترويجي الذي يمكنك إرساله مرة أخرى\n\nتفاصيل الفيديو -"
 ],
 [
  "Warp Build 1 Year",
  "\n⚡️ تسليم القسيمة الفورية\n✔️ استردها على حسابك الخاص\n🚫 لا يوجد ضمان بعد التفعيل\n"
 ],
 [
  "Zoom Pro 14D",
  "تكبير 14D يوما\nالتنسيق: البريد الإلكتروني | كلمة المرور \n\nالوصول إلى البريد الإلكتروني: \nhttps://sengare.art/check-inbox"
 ]
]
