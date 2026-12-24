"""Shared button builder, navigation registry and one-time override reset.

Every screen (home, sections/folders, products, navigation) builds buttons
through make_button/nav_btn/product_btn so name/icon overrides saved from
the owner panel (ui_button_labels + category_icons, keyed by button key)
are reflected everywhere with unchanged callbacks. The Bot API payload
carries style (primary/success/danger) and icon_custom_emoji_id whenever
an icon is set; the fallback emoji stays in the text (animated_button_icons
decorate_button contract, not re-implemented here).
"""

RESET_KEY = "button_layout_reset_20261224"

# key -> (arabic, english, style)
NAV_BUTTONS = {
    "nav_back": ("رجوع", "Back", "danger"),
    "nav_main": ("القائمة الرئيسية", "Main menu", "danger"),
    "nav_next": ("التالي", "Next", "primary"),
    "nav_prev": ("السابق", "Previous", "primary"),
    "nav_buy": ("شراء", "Buy", "success"),
    "nav_folders": ("عرض بالمجلدات", "View by folders", "primary"),
    "nav_search": ("بحث", "Search", "primary"),
    "nav_available": ("المتوفر", "Available", "success"),
    "nav_cancel": ("إلغاء", "Cancel", "danger"),
    "nav_refresh": ("تحديث", "Refresh", "primary"),
}


def _lang(s, cid):
    try:
        return s.lang(cid)
    except Exception:
        return "ar"


def make_button(s, cid, key, default_label, action=None, style=None,
                icon=None, url=None, web_app=None, suffix=""):
    """One shared builder: override name/icon by key, keep callback."""
    label = default_label
    if key:
        try:
            label = s.ui_label(key, default_label)
        except Exception:
            label = default_label
        if not icon:
            try:
                icon = s.ui_icon(key)
            except Exception:
                icon = None
    if suffix:
        label = f"{label}{suffix}"
    try:
        return s.btn(label, action, icon=icon, style=style, url=url, web_app=web_app)
    except TypeError:
        button = s.btn(label, action, icon=icon, style=style)
        if isinstance(button, dict):
            if url:
                button.pop("callback_data", None); button["url"] = url
            if web_app:
                button.pop("callback_data", None); button["web_app"] = {"url": web_app} if isinstance(web_app, str) else web_app
        return button


def nav_btn(s, cid, key, action, style=None, suffix=""):
    ar, en, default_style = NAV_BUTTONS[key]
    label = ar if _lang(s, cid) == "ar" else en
    button = make_button(s, cid, key, label, action,
                         style=style or default_style, suffix=suffix)
    button['_edit_key'] = key
    return button


def product_btn(s, cid, key, default_label, action, icon=None, suffix=""):
    """Product buttons are always green (success); rename is display-only."""
    return make_button(s, cid, key, default_label, action, style="success",
                       icon=icon, suffix=suffix)


def reset_overrides_once(s):
    """Zero every previous button name/icon override exactly once.

    Touches only override storage: ui_button_labels (names),
    category_icons (custom emoji icons, incl. ui_icon customizations)
    and any legacy ui_icons/button_icons table if present. Products,
    prices, stock, orders, users, balances, wallet, payment methods,
    welcome image and admin accounts are never touched.
    """
    try:
        with s.db() as c:
            c.execute("CREATE TABLE IF NOT EXISTS content_migrations "
                      "(key TEXT PRIMARY KEY, done_at INTEGER)")
            if c.execute("SELECT 1 FROM content_migrations WHERE key=?",
                         (RESET_KEY,)).fetchone():
                return False
            tables = {r[0] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("ui_button_labels", "category_icons",
                          "ui_icons", "button_icons"):
                if table in tables:
                    c.execute(f"DELETE FROM {table}")
            c.execute("INSERT INTO content_migrations(key,done_at) "
                      "VALUES(?,strftime('%s','now'))", (RESET_KEY,))
        return True
    except Exception:
        return False


def install(s):
    reset_overrides_once(s)
    labels = getattr(s, "UI_ICON_LABELS", None)
    if isinstance(labels, dict):
        for key, (ar, en, _style) in NAV_BUTTONS.items():
            labels.setdefault(key, (ar, en))
    s.make_button = lambda cid, key, label, action=None, **kw: make_button(
        s, cid, key, label, action, **kw)
    s.nav_btn = lambda cid, key, action, **kw: nav_btn(s, cid, key, action, **kw)
    s.product_btn = lambda cid, key, label, action, **kw: product_btn(
        s, cid, key, label, action, **kw)
