"""Merchant catalogue and owner-configured product announcements."""
import re
from decimal import Decimal, ROUND_HALF_UP

import product_announcements
import storefront as s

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
PAGE_SIZE = 12
# Welcome buttons حسابات AI / مفاتيح API read the same central catalog the
# mini-app admin panel edits (admin_products, synced to soqid.app).  The
# editable category_id (ai_accounts / api_keys) decides first, so the owner
# can move any product between the two buttons from the panel; otherwise
# brand-category AI products are accounts unless the name says key/credit.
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
    return "success" if stock(pid) > 0 and s.can_order(pid) else "danger"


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
    if category in AI_SECTIONS:
        return AI_SECTIONS[category][getattr(s, 'lang', lambda _cid: 'ar')(cid) == 'en']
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


def shop(api, cid):
    groups = catalog()
    ai_groups = ai_catalog()
    s.UI_ICON_LABELS.setdefault("ui_shop_search", "🔍 ابحث عن المنتجات / Search products")
    s.UI_ICON_LABELS.setdefault("ui_shop_available", "✅ المتوفر / Available")
    s.UI_ICON_LABELS.setdefault("shop_all_products", "🛍️ جميع المنتجات / All products")
    rows = [
        [s.btn(s.ui_label("ui_shop_search", s.tr(cid, "🔍 ابحث عن المنتجات", "🔍 Search products")),
               "merchant:search", s.ui_icon("ui_shop_search"))],
        [s.btn(s.ui_label("ui_shop_available", s.tr(cid, "✅ المتوفر", "✅ Available")),
               "merchant:available", s.ui_icon("ui_shop_available"))],
    ]
    ai_buttons = []
    for category, ids in ai_groups.items():
        if not shop_section_visible(category):
            continue
        count = stock_total(ids)
        category_default = category_name(cid, category)
        s.UI_ICON_LABELS.setdefault(category, category_default)
        label = s.ui_label(category, category_default)
        ai_buttons.append(s.btn(f"{label} ({count})",
                                "merchant:section:" + category,
                                s.ui_icon(category), style="primary"))
    if ai_buttons:
        rows.extend([ai_buttons[index:index + 2] for index in range(0, len(ai_buttons), 2)])

    buttons = []
    for category, ids in groups.items():
        if not shop_section_visible(category):
            continue
        count = stock_total(ids)
        category_default = category_name(cid, category)
        s.UI_ICON_LABELS.setdefault(category, category_default)
        label = s.ui_label(category, category_default)
        buttons.append(s.btn(f"{label} ({count})", "merchant:section:" + category,
                             s.product_button_icon(category, cid) or s.ui_icon(category),
                             style="primary"))
    rows.extend([buttons[index:index + 2] for index in range(0, len(buttons), 2)])

    total = stock_total(all_visible_product_ids())
    if shop_shortcut_visible():
        label = s.ui_label("shop_all_products",
                           s.tr(cid, "🛍️ جميع المنتجات", "🛍️ All products"))
        rows.append([s.btn(f"{label} ({total})", "merchant:section:all_products",
                           s.ui_icon("shop_all_products"))])
    rows.append([s.btn(s.tr(cid, "↩️ رجوع", "↩️ Back"), "home", style="primary")])

    balance = s.wallet_balance(cid).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = render_shop_intro(cid, balance)
    links = []
    for key, label in (("welcome_channel_url", "القناة"), ("welcome_group_url", "المجموعة")):
        url = setting(key, "")
        if url and "example.com" not in url and url.startswith("https://"):
            links.append('<a href="' + s.esc(url) + '">' + s.tr(cid, label, "Channel" if label == "القناة" else "Community") + '</a>')
    if links:
        text += "\n\n" + " · ".join(links)
    return s.send(api, cid, text, s.kb(rows))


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


def section(api, cid, category, page=0):
    if category in ("all_products", "available"):
        candidates = all_visible_product_ids()
        if category == "available":
            candidates = [pid for pid in candidates if stock(pid) > 0 and s.can_order(pid)]
    elif category in AI_SECTIONS:
        candidates = ai_catalog()[category]
    else:
        groups = catalog()
        if category not in groups:
            return shop(api, cid)
        candidates = groups[category]
    page = min(max(0, page), max(0, (len(candidates) - 1) // PAGE_SIZE))
    rows = []
    for pid in candidates[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
        quantity = stock(pid)
        title = ("🍋 " if pid == APPLE else "") + s.name(pid, cid)
        quantity_label = s.tr(cid, f"المخزون: {quantity}", f"Stock: {quantity}")
        item_icon = s.product_button_icon(pid, cid) or (s.ui_icon(pid) if category == "all_products" else s.ui_icon(category))
        rows.append([s.btn(f"{title} · {unit_price(pid, cid)} · {quantity_label}", "item:" + pid,
                           item_icon, style=product_style(pid))])
    if page or (page + 1) * PAGE_SIZE < len(candidates):
        nav = []
        if page:
            nav.append(s.btn(s.tr(cid, "السابق", "Previous"), f"merchant:section:{category}:{page - 1}"))
        if (page + 1) * PAGE_SIZE < len(candidates):
            nav.append(s.btn(s.tr(cid, "التالي", "Next"), f"merchant:section:{category}:{page + 1}"))
        rows.append(nav)
    rows.append([s.btn(s.tr(cid, "↩️ المنتجات", "↩️ Products"), "merchant:shop"),
                 s.btn(s.tr(cid, "🔄 تحديث", "🔄 Refresh"), f"merchant:section:{category}:{page}", style="primary")])
    message = s.tr(cid, "اختر المنتج لعرض الوصف والتفاصيل.", "Choose a product to see details.") if candidates else s.tr(cid, "لا توجد منتجات في هذا القسم حاليًا.", "There are no products in this category yet.")
    title = s.tr(cid, "✅ المنتجات المتوفرة", "✅ Available products") if category == "available" else (s.tr(cid, "🛍️ جميع المنتجات", "🛍️ All products") if category == "all_products" else category_name(cid, category))
    return s.send(api, cid, "<b>" + s.esc(title) + "</b>\n\n" + message, s.kb(rows))


def featured(api, cid):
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
    rows.append([s.btn(s.tr(cid, "🛍 تصفح المتجر", "🛍 Browse shop"), "merchant:shop")])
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
        if value == "merchant:search":
            with s.db() as db:
                db.execute("INSERT OR REPLACE INTO admin_state VALUES (?,?,?)",
                           (cid, "merchant_product_search", ""))
            return s.send(api, cid,
                s.tr(cid, "أرسل اسم المنتج الذي تبحث عنه.", "Send the product name you are looking for."),
                s.kb([[s.btn(s.tr(cid, "❌ إلغاء", "❌ Cancel"), "merchant:shop")]]))
        if value == "merchant:available":
            return section(api, cid, "available")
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
            return shop(api, cid)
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
                return shop(api, cid)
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
        if cid is None:
            return False
        with s.db() as db:
            row = db.execute("SELECT 1 FROM admin_state WHERE cid=? AND action='merchant_product_search'",
                             (cid,)).fetchone()
        if not row:
            return False
        query = (message.get("text") or "").strip()
        with s.db() as db:
            db.execute("DELETE FROM admin_state WHERE cid=? AND action='merchant_product_search'", (cid,))
        if query.startswith("/") or query in ("", "❌ إلغاء", "❌ Cancel"):
            return shop(api, cid)
        matches = []
        for pid in all_visible_product_ids():
            name = s.name(pid, cid)
            if query.casefold() in (name + " " + pid).casefold():
                matches.append(pid)
        rows = []
        for pid in matches[:PAGE_SIZE]:
            quantity = stock(pid)
            label = f"{s.name(pid, cid)} · {unit_price(pid, cid)} · {s.tr(cid, f'المخزون: {quantity}', f'Stock: {quantity}')}"
            rows.append([s.btn(label, "item:" + pid, s.product_button_icon(pid, cid),
                               style=product_style(pid))])
        if not rows:
            rows.append([s.btn(s.tr(cid, "↩️ المنتجات", "↩️ Products"), "merchant:shop")])
            return s.send(api, cid,
                s.tr(cid, "لم أجد منتجًا بهذا الاسم. جرّب كلمة أخرى.", "No matching products. Try another search term."),
                s.kb(rows))
        rows.append([s.btn(s.tr(cid, "↩️ المنتجات", "↩️ Products"), "merchant:shop")])
        return s.send(api, cid,
            s.tr(cid, f"🔍 نتائج البحث عن: <b>{s.esc(query)}</b>", f"🔍 Search results for: <b>{s.esc(query)}</b>"),
            s.kb(rows))

    def message_input(api, message):
        return product_search_input(api, message) or shop_settings_input(api, message) or owner_input(api, message) or channel_input(api, message) or original_input(api, message)

    if not getattr(s, '_pandora_home_override', False):
        s.home = shop
    s.products = shop
    namespace.update(action=action, handle_action=action,
                     show_start=s.start,
                     show_home=namespace.get('show_home', shop), show_products=shop,
                     handle_admin_delivery=message_input, tick_channel_catalog=announcements,
                     tick_auto_ads=None)
