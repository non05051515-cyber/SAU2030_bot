"""SOQID customer home and category preferences.

Only presentation and existing callbacks are changed. Store records remain intact.
"""
import owner_buttons


HOME_BUTTONS = (
    ("home_website", "🌐 الموقع الميني", "🌐 Mini Site"),
    ("home_settings", "\u2699\ufe0f \u0627\u0644\u0625\u0639\u062f\u0627\u062f\u0627\u062a", "Settings"),
    ("home_shop", "\U0001f6cd \u0627\u0644\u0645\u0646\u062a\u062c\u0627\u062a", "Products"),
    ("home_prices", "قائمة الأسعار", "Price list"),    ("home_transactions", "المعاملات", "Transactions"),    ("home_reviews", "التقييمات", "Reviews"),    ("home_warranty", "الضمان", "Warranty"),    ("wallet_stars", "نجوم تيليجرام", "Telegram Stars"),
    ("wallet_other", "طرق دفع أخرى", "Other payment methods"),
    ("home_ai_keys", "\u0645\u0641\u0627\u062a\u064a\u062d API", "AI Keys"),
    ("home_wallet", "💰 المحفظة", "💰 Wallet"),
    ("home_orders", "📦 طلباتي", "📦 Orders"),
    ("home_profile", "👤 حسابي", "👤 Profile"),
    ("home_referrals", "🌟 الإحالات", "🌟 Refer & Earn"),
    ("home_api", "🔗 API", "🔗 API"),
    ("home_support", "💬 الدعم", "💬 Support"),
    ("home_language", "🌐 اللغة", "🌐 Language"),
    ("home_supplier", "🏷️ كن مورّدًا", "🏷️ Become our supplier"),
)


SHOP_PAGE_BUTTONS = (
    ("shop_all_products", "🛍️ المنتجات", "🛍️ Products"),
    ("ai_accounts", "🤖 حسابات AI", "🤖 AI Accounts"),
    ("api_keys", "مفاتيح API", "API Keys"),
)


def home_button(storefront, cid, key, action=None, style=None, url=None):
    entry = next((item for item in HOME_BUTTONS if item[0] == key), None)
    if not entry:
        return storefront.btn(key, action, storefront.ui_icon(key), style=style)
    _, ar, en = entry
    label = storefront.ui_label(key, storefront.tr(cid, ar, en))     ; _clean = {"home_website": "🌐 الموقع الميني", "home_shop": "المتجر", "home_wallet": "شراء نقاط", "home_orders": "طلباتي", "home_profile": "حسابي", "home_ai_keys": "مفاتيح API", "home_referrals": "إحالة", "home_support": "الدعم", "home_language": "اللغة"}; label=_clean.get(key,label)      ; _clean.get(key, label)
    if key == "home_website":
        website = "https://t.me/ChatAi2030_bot?profile".strip()
        if not website.startswith(("https://", "http://")):
            website = "https://t.me/ChatAi2030_bot?profile"
        button = {"text": label, "url": website}
        icon = storefront.ui_icon(key)
        if icon:
            button["icon_custom_emoji_id"] = icon
        if style:
            button["style"] = style
        return button
    return storefront.btn(label, action, storefront.ui_icon(key), style=style)


def install(storefront):
    storefront._pandora_home_override = True
    def home(api, cid):
        website = "https://t.me/ChatAi2030_bot?profile".strip()
        if not website.startswith(("https://", "http://")):
            website = "https://t.me/ChatAi2030_bot?profile"

        text = storefront.tr(
            cid,
            "👋 أهلًا بكم في متجر SOQID الرقمي!\n\n"
            "💬 للدعم والاستفسارات: " + storefront.SUPPORT + "\n"
            "🌐 موقعنا الإلكتروني: " + website + "\n\n"
            "اختر الخدمة من القائمة:",
            "👋 Welcome to the SOQID Digital Store!\n\n"
            "💬 Support: " + storefront.SUPPORT + "\n"
            "🌐 Website: " + website + "\n\n"
            "Choose a service:"
        )
        try:
            _bal = storefront.wallet_balance(cid)
        except Exception:
            _bal = 0
        text = storefront.tr(cid, f"المعرف: {cid}\nالرصيد الحالي: {_bal}\n\n", f"ID: {cid}\nCurrent balance: {_bal}\n\n") + text  # account card
        text = """💎✨ <b>SOQID | سوقيد</b> ✨💎
🛍️ <b>متجرك الرقمي الفخم</b>
━━━━━━━━━━━━━━
""" + text + """
📢 قناة الإعلانات: @SAU2030_k
𝕏 حسابنا: @SOQ_ID
━━━━━━━━━━━━━━"""; rows = [
            [home_button(storefront, cid, "home_shop", "merchant:shop", style="success")],
            [home_button(storefront, cid, "home_prices", "merchant:shop"), home_button(storefront, cid, "home_wallet", "wallet")],
            [home_button(storefront, cid, "home_transactions", "wallet"), home_button(storefront, cid, "home_orders", "myorders"), home_button(storefront, cid, "home_profile", "profile", style="success")],
            [home_button(storefront, cid, "home_ai_keys", "merchant:aikeys", style="success")],
            [home_button(storefront, cid, "home_referrals", "referrals")],
            [home_button(storefront, cid, "home_reviews", "support"), home_button(storefront, cid, "home_warranty", "support"), home_button(storefront, cid, "home_support", "support", style="danger")],
            [home_button(storefront, cid, "home_language", "settings:lang", style="primary")], [home_button(storefront, cid, "home_website", url="https://t.me/ChatAi2030_bot?profile", style="primary")],
        ]
        rows.extend(owner_buttons.controls(storefront, cid))
        storefront.send(api, cid, text, storefront.kb(rows))

    def start(api, cid):
        storefront.reset_navigation_state(cid)
        home(api, cid)

    storefront.home = home
    storefront.start = start
    storefront.admin_panel = home
    def wallet_screen(api, cid):
        try:
            bal = storefront.wallet_balance(cid)
        except Exception:
            bal = 0
        total = None
        try:
            row = storefront.db.execute("SELECT COALESCE(SUM(amount),0) FROM wallet_topups WHERE cid=? AND status='approved'", (cid,)).fetchone()
            total = row[0] if row else None
        except Exception:
            total = None
        lines = [storefront.tr(cid, "محفظتي", "My wallet"), storefront.tr(cid, f"المعرف: {cid}", f"ID: {cid}"), storefront.tr(cid, f"الرصيد الحالي: {bal}", f"Current balance: {bal}")]
        if total is not None:
            lines.append(storefront.tr(cid, f"إجمالي ما شحنته: {total}", f"Total topped up: {total}"))
        lines.append(storefront.tr(cid, "اختر طريقة الشحن:", "Choose a top-up method:"))
        rows = [[home_button(storefront, cid, "wallet_stars", "wallet:topup", style="primary")], [home_button(storefront, cid, "wallet_other", None, url=storefront.miniapp_url(), style="primary")], [__import__("button_layout").nav_btn(storefront, cid, "nav_back", "home")]]
        storefront.send(api, cid, chr(10).join(lines), storefront.kb(rows))
    storefront.G["show_wallet"] = wallet_screen
    storefront.wallet_screen = wallet_screen
    storefront.G["show_home"] = home
    storefront.G["show_start"] = start
    _install_category_overrides(storefront)


# Preserve existing category names and visibility settings.
def _install_category_overrides(storefront):
    def ensure_tables():
        with storefront.db() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS owner_button_hidden(
                kind TEXT NOT NULL, item_id TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY(kind,item_id))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS category_icons(
                pid TEXT PRIMARY KEY, custom_emoji_id TEXT NOT NULL)""")

    if not getattr(storefront, "_owner_button_category_label_installed", False):
        original = storefront.category_label
        def editable_category_label(pid, cid=0):
            product = storefront.G.get("PRODUCTS", {}).get(pid)
            if product and pid != "youtube":
                prefs = storefront.prefs(cid)
                return storefront.text_override(pid, "category_name", prefs[0], product.get("name", pid))
            return original(pid, cid)
        storefront._owner_original_category_label = original
        storefront.category_label = editable_category_label
        storefront._owner_button_category_label_installed = True

    if not getattr(storefront, "_owner_button_category_visibility_installed", False):
        original_visibility = storefront.category_visible
        def editable_category_visibility(pid):
            ensure_tables()
            with storefront.db() as conn:
                hidden = conn.execute(
                    "SELECT hidden FROM owner_button_hidden WHERE kind='category' AND item_id=?",
                    (str(pid),)
                ).fetchone()
            if hidden and hidden[0]:
                return False
            return original_visibility(pid)
        storefront._owner_original_category_visible = original_visibility
        storefront.category_visible = editable_category_visibility
        storefront._owner_button_category_visibility_installed = True
