"""SOQID customer home and owner control panel.

Only presentation and existing callbacks are changed. Store records remain intact.
"""
import os
import json
import secrets


HOME_BUTTONS = (
    ("home_website", "🌐 الموقع الميني", "🌐 Mini Site"),
    ("home_settings", "\u2699\ufe0f \u0627\u0644\u0625\u0639\u062f\u0627\u062f\u0627\u062a", "Settings"),
    ("home_ownerbuttons", "\U0001f39b \u062a\u0639\u062f\u064a\u0644 \u0627\u0644\u0623\u0632\u0631\u0627\u0631", "Edit buttons"),
    ("home_welcome", "\U0001f5bc \u062a\u063a\u064a\u064a\u0631 \u0635\u0648\u0631\u0629 \u0627\u0644\u062a\u0631\u062d\u064a\u0628", "Welcome image"),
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
    ("home_owner", "👑 لوحة المالك", "👑 Owner panel"),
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
            [],
        ]
        if cid == storefront.G.get("ADMIN_ID"):
            rows.append([home_button(storefront, cid, "home_owner", "admin"), home_button(storefront, cid, "home_ownerbuttons", "ownerbuttons"), home_button(storefront, cid, "home_welcome", "welcome:photo")])
        storefront.send(api, cid, text, storefront.kb(rows))

    def start(api, cid):
        storefront.reset_navigation_state(cid)
        home(api, cid)

    def owner_panel(api, cid):
        if not (cid == storefront.G.get("ADMIN_ID")):
            return home(api, cid)
        button = storefront.btn
        rows = [
            [button("🔄 نبدأ من جديد", "home")],
            [button("🏦 إضافة / إدارة طرق الدفع", "pm:list")],
            [button("✏️ تعديل اسم الزر + أيقونة متحركة", "ownerbuttons:menu")],
            [button("📝 إعداد رسالة جميع المنتجات والأقسام", "merchant:shopsettings")],
            [button("⚙️ أزرار أخرى", "admin:buttonlabels")],
            [button("📦 إدارة التوفر والكمية", "admin:stock")],
            [button("🎟 أكواد الخصم", "couponadmin:list")],
            [button("إعداد صفحة أكواد ChatGPT", "codeui:panel")],
            [button("🔗 إعداد رابط المورد", "admin:pandoralink")],
            [button("🎛️ تعديل الأزرار", "ownerbuttons:menu"), button("🖼️ تغيير صورة الترحيب", "welcome:photo")], [button("✏️ تعديل اسم زر", "ownerbuttons:menu"), button("🎨 إضافة أيقونة للزر", "ownerbuttons:menu")], [button("📊 الإحصائيات", "admin:stats")],
            [button("↩️ رجوع للمتجر", "home")],
        ]
        storefront.send(api, cid, "👑 <b>لوحة المالك</b>\nاختر الإجراء المطلوب:", storefront.kb(rows))

    storefront.home = home
    storefront.start = start
    storefront.admin_panel = owner_panel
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
    _install_owner_button_editor(storefront)


# Owner button editor: one guided workflow for category/product names and icons.
def _install_owner_button_editor(storefront):
    """Install the private button editor without touching product/order records."""
    def ensure_tables():
        with storefront.db() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS owner_button_targets(
                token TEXT PRIMARY KEY, cid INTEGER NOT NULL, kind TEXT NOT NULL,
                item_id TEXT NOT NULL, page INTEGER NOT NULL DEFAULT 0)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS owner_button_hidden(
                kind TEXT NOT NULL, item_id TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY(kind,item_id))""")
            conn.execute("""CREATE TABLE IF NOT EXISTS category_icons(
                pid TEXT PRIMARY KEY, custom_emoji_id TEXT NOT NULL)""")

    def owner_only(cid):
        return cid == storefront.G.get("ADMIN_ID")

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

    def button_items(kind, cid):
        items, seen = [], set()
        if kind == "home":
            return [(key, storefront.ui_label(key, storefront.tr(cid, ar, en)))
                    for key, ar, en in HOME_BUTTONS]
        if kind == "shop":
            return [(key, storefront.ui_label(key, storefront.tr(cid, ar, en)))
                    for key, ar, en in SHOP_PAGE_BUTTONS]
        if kind == "navigation":
            import button_layout as _bl
            return [(k, storefront.ui_label(k, v[0] if ar else v[1])) for k, v in __import__("button_layout").NAV_BUTTONS.items()]
        if kind == "sections":
            import merchant_catalog as _mc
            _mc=__import__("merchant_catalog"); _ks=list(_mc.MINI_SECTION_ORDER)+[k for k in ("api_keys","ai_accounts") if k not in _mc.MINI_SECTION_ORDER]
            return [(f"section:{k}", storefront.ui_label(f"section:{k}", _mc.MINI_SECTION_NAMES.get(k, k))) for k in _ks]
        if kind == "categories":
            for pid, product in storefront.G.get("PRODUCTS", {}).items():
                if pid not in seen:
                    seen.add(pid)
                    items.append((str(pid), storefront.category_label(pid, cid) or product.get("name", pid)))
            with storefront.db() as conn:
                custom = conn.execute("SELECT cid,name FROM admin_categories ORDER BY rowid").fetchall()
            for pid, label in custom:
                pid = str(pid)
                if pid not in seen:
                    seen.add(pid)
                    items.append((pid, storefront.category_label(pid, cid) or label))
            return items

        for pid in storefront.VARIANTS:
            pid = str(pid)
            if pid not in seen:
                seen.add(pid)
                items.append((pid, storefront.name(pid, cid)))
        with storefront.db() as conn:
            custom_products = conn.execute("SELECT pid,name FROM admin_products ORDER BY rowid").fetchall()
        for pid, label in custom_products:
            pid = str(pid)
            if pid not in seen:
                seen.add(pid)
                items.append((pid, storefront.name(pid, cid) or label))
        for pid, product in storefront.G.get("PRODUCTS", {}).items():
            if pid in seen:
                continue
            try:
                children = storefront.products_in_category(pid)
            except Exception:
                children = [pid]
            if children == [pid]:
                seen.add(pid)
                items.append((str(pid), storefront.name(pid, cid) or product.get("name", pid)))
        return items

    def show_menu(api, cid):
        rows = [
            [storefront.btn("📦 المنتجات", "ownerbuttons:list:products:0")],
            [storefront.btn("📁 الأقسام", "ownerbuttons:list:categories:0")],
            [storefront.btn("🏠 أزرار الصفحة الرئيسية", "ownerbuttons:list:home:0")],
            [storefront.btn("🛍 زر صفحة المنتجات", "ownerbuttons:list:shop:0")],
            [storefront.btn(storefront.tr(cid, "التنقل", "Navigation"), "ownerbuttons:list:navigation:0", style="primary")],
            [storefront.btn(storefront.tr(cid, "المجلدات", "Sections"), "ownerbuttons:list:sections:0", style="primary")],
            [storefront.btn("↩️ لوحة المالك", "admin")],
        ]
        storefront.send(api, cid,
            "🎨 <b>تعديل اسم الزر والأيقونة المتحركة</b>\n\nاختر المنتجات أو الأقسام أو أزرار الصفحات:",
            storefront.kb(rows))

    def show_list(api, cid, kind, page=0):
        if kind not in ("products", "categories", "home", "shop", "navigation", "sections"):
            return show_menu(api, cid)
        ensure_tables()
        items = button_items(kind, cid)
        page_size = 25
        last_page = max(0, (len(items) - 1) // page_size)
        page = max(0, min(int(page or 0), last_page))
        selected = items[page * page_size:(page + 1) * page_size]
        rows = []
        with storefront.db() as conn:
            conn.execute("DELETE FROM owner_button_targets WHERE cid=?", (cid,))
            for item_id, label in selected:
                token = secrets.token_hex(4)
                conn.execute(
                    "INSERT INTO owner_button_targets(token,cid,kind,item_id,page) VALUES (?,?,?,?,?)",
                    (token, cid, kind, item_id, page))
                rows.append([storefront.btn(
                    str(label)[:60], "ownerbuttons:item:" + token, storefront.ui_icon(item_id))])
        title = {"products": "المنتجات", "categories": "الأقسام",
                 "home": "أزرار الصفحة الرئيسية", "shop": "زر صفحة المنتجات", "navigation": "Navigation", "sections": "Sections" }[kind]
        if page > 0 or page < last_page:
            nav = []
            if page > 0:
                nav.append(storefront.btn("⬅️ السابق", f"ownerbuttons:list:{kind}:{page-1}"))
            if page < last_page:
                nav.append(storefront.btn("التالي ➡️", f"ownerbuttons:list:{kind}:{page+1}"))
            rows.append(nav)
        rows.append([storefront.btn("↩️ اختيار نوع آخر", "ownerbuttons:menu")])
        storefront.send(api, cid, f"اختر من <b>{title}</b> لتعديل الاسم أو الأيقونة:",
                        storefront.kb(rows))

    def target(cid, token):
        ensure_tables()
        with storefront.db() as conn:
            return conn.execute(
                "SELECT kind,item_id,page FROM owner_button_targets WHERE token=? AND cid=?",
                (token, cid)).fetchone()

    def item_label(cid, kind, item_id):
        ar = storefront.tr(cid, "ar", "en") == "ar"
        if kind == "navigation":
            v = __import__("button_layout").NAV_BUTTONS.get(item_id)
            return storefront.ui_label(item_id, v[0] if ar else v[1]) if v else item_id
        if kind == "sections":
            _mc = __import__("merchant_catalog")
            k = item_id.split(":", 1)[-1]
            d = _mc.AI_SECTIONS.get(k, (_mc.MINI_SECTION_NAMES.get(k, k), _mc.MINI_SECTION_NAMES.get(k, k)))
            return storefront.ui_label(item_id, d[0] if ar else d[1])
        if kind in ("home", "shop"):
            choices = HOME_BUTTONS if kind == "home" else SHOP_BUTTONS
            entry = next((x for x in choices if x[0] == item_id), None)
            if entry:
                return storefront.ui_label(item_id, storefront.tr(cid, entry[1], entry[2]))
            return item_id
        return category_label(cid, item_id)
    def category_hidden(item_id):
        ensure_tables()
        with storefront.db() as conn:
            row = conn.execute(
                "SELECT hidden FROM owner_button_hidden WHERE kind='category' AND item_id=?",
                (str(item_id),)).fetchone()
        return bool(row and row[0])

    def shop_hidden(item_id):
        ensure_tables()
        with storefront.db() as conn:
            row = conn.execute(
                "SELECT hidden FROM owner_button_hidden WHERE kind='shop' AND item_id=?",
                (str(item_id),)).fetchone()
        return bool(row and row[0])

    def show_detail(api, cid, token, item=None):
        item = item or target(cid, token)
        if not item:
            return show_menu(api, cid)
        kind, item_id, page = item
        label = item_label(cid, kind, item_id)
        hidden = (category_hidden(item_id) if kind == "categories" else
                  (shop_hidden(item_id) if kind == "shop" else
                   (False if kind in ("home", "navigation", "sections") else not storefront.product_visible(item_id))))
        visibility_text = "✅ إظهار الزر في المتجر" if hidden else "🗑 حذف الزر كاملًا من المتجر"
        rows = [
            [storefront.btn(storefront.tr(cid, "تعديل الاسم", "Rename"), "ownerbuttons:edit:" + token, style="primary")],
            [storefront.btn(storefront.tr(cid, "إضافة أيقونة", "Add icon"), "ownerbuttons:icon:" + token, style="primary")],
        ]
        if kind not in ("home", "navigation", "sections"):
            rows.append([storefront.btn(visibility_text, "ownerbuttons:hide:" + token)])
        rows += [
            [storefront.btn("🧹 مسح الاسم والأيقونة المخصصة", "ownerbuttons:reset:" + token)],
            [storefront.btn("↩️ رجوع للقائمة", "ownerbuttons:back:" + token)],
        ]
        storefront.send(api, cid, "🎨 <b>" + storefront.esc(str(label)) + "</b>\nاختر التعديل المطلوب:",
                        storefront.kb(rows))

    def set_icon(pid, emoji_id):
        canonical = storefront.LEGACY.get(pid, pid)
        with storefront.db() as conn:
            conn.execute("INSERT OR REPLACE INTO category_icons(pid,custom_emoji_id) VALUES (?,?)",
                         (canonical, str(emoji_id)))
        if canonical in storefront.G.get("PRODUCTS", {}):
            storefront.G["PRODUCTS"][canonical]["custom_emoji_id"] = str(emoji_id)
        storefront.G.setdefault("CONFIG", {})["custom_icons_enabled"] = True

    def emoji_entity(message):
        text = message.get("text") or ""
        custom = next((e for e in (message.get("entities") or [])
                       if e.get("type") == "custom_emoji" and e.get("custom_emoji_id")), None)
        if not custom:
            return None, text
        start_units = int(custom.get("offset", 0))
        end_units = start_units + int(custom.get("length", 0))
        def char_index(units):
            count = 0
            for index, char in enumerate(text):
                if count >= units:
                    return index
                count += len(char.encode("utf-16-le")) // 2
                if count >= units:
                    return index + 1
            return len(text)
        left, right = char_index(start_units), char_index(end_units)
        return str(custom["custom_emoji_id"]), (text[:left] + text[right:]).strip()

    def show_edit_prompt(api, cid, token, kind, item_id, stage="label"):
        with storefront.db() as conn:
            conn.execute("INSERT OR REPLACE INTO admin_state VALUES (?,?,?)",
                (cid, "owner_button_edit", json.dumps({
                    "token": token, "kind": kind, "item_id": item_id, "stage": stage
                }, ensure_ascii=False)))
        prompt = ("أرسل الاسم الجديد للزر. يمكنك إرفاق الإيموجي المتحركة في نفس الرسالة، "
                  "أو إرسال الاسم ثم الأيقونة في الرسالة التالية.\n\nأرسل /cancel للإلغاء.")
        if stage == "icon":
            prompt = "أرسل الإيموجي المتحركة المخصصة الآن، أو /cancel للإلغاء."
        storefront.send(api, cid, prompt,
                        storefront.kb([[storefront.btn("❌ إلغاء", "ownerbuttons:back:" + token)]]))

    def finish_edit(api, cid, token, text):
        with storefront.db() as conn:
            conn.execute("DELETE FROM admin_state WHERE cid=? AND action='owner_button_edit'", (cid,))
        storefront.send(api, cid, text)
        show_detail(api, cid, token)
        return True

    def owner_button_message(api, message):
        cid = message.get("chat", {}).get("id")
        if not (cid == storefront.G.get("ADMIN_ID")):
            return False
        ensure_tables()
        with storefront.db() as conn:
            row = conn.execute(
                "SELECT value FROM admin_state WHERE cid=? AND action='owner_button_edit'", (cid,)
            ).fetchone()
        if not row:
            return False
        try:
            state = json.loads(row[0])
        except Exception:
            state = {}
        raw = (message.get("text") or "").strip()
        print("owner_button state matched", state.get("stage"), flush=True); token = state.get("token", "")
        kind, item_id = state.get("kind"), state.get("item_id")
        if raw.lower() in ("/cancel", "/start"):
            return finish_edit(api, cid, token, "تم الإلغاء.")
        if state.get("stage") == "label":
            emoji_id, label = emoji_entity(message)
            if not label or len(label) > 64:
                storefront.send(api, cid, "أرسل اسمًا من 1 إلى 64 حرفًا. ويمكنك إرفاق إيموجي متحركة معه.")
                return True
            canonical = storefront.LEGACY.get(str(item_id), str(item_id))
            with storefront.db() as conn:
                if kind in ("home", "shop", "navigation", "sections"):
                    conn.execute("CREATE TABLE IF NOT EXISTS ui_button_labels(key TEXT PRIMARY KEY, label TEXT NOT NULL)")
                    conn.execute("INSERT OR REPLACE INTO ui_button_labels(key,label) VALUES (?,?)",
                                 (str(item_id), label))
                else:
                    field = "category_name" if kind == "categories" else "name"
                    conn.execute("INSERT OR REPLACE INTO product_text(pid,field,lang,value) VALUES (?,?,?,?)",
                                 (canonical, field, "ar", label))
            if emoji_id:
                set_icon(str(item_id), emoji_id)
                return finish_edit(api, cid, token, "✅ تم حفظ الاسم والأيقونة المتحركة معًا.")
            state["stage"] = "icon"
            with storefront.db() as conn:
                conn.execute("UPDATE admin_state SET value=? WHERE cid=? AND action='owner_button_edit'",
                             (json.dumps(state, ensure_ascii=False), cid))
            storefront.send(api, cid, "✅ حُفظ الاسم. أرسل الآن الإيموجي المتحركة كرسالة، أو /skip للإبقاء على الأيقونة الحالية.")
            return True
        if state.get("stage") == "icon":
            if raw.lower() == "/skip":
                return finish_edit(api, cid, token, "✅ تم حفظ الاسم، والإبقاء على الأيقونة الحالية.")
            emoji_id, _ = emoji_entity(message)
            if not emoji_id:
                storefront.send(api, cid, "لم أجد إيموجي متحركة مخصصة. أرسل الإيموجي نفسها من لوحة إيموجي تيليجرام، أو /skip.")
                return True
            set_icon(str(item_id), emoji_id)
            return finish_edit(api, cid, token, "✅ تم حفظ الاسم والأيقونة المتحركة.")
        return False

    def owner_button_action(api, cid, value):
        if not str(value).startswith("ownerbuttons:"):
            return False
        if not owner_only(cid):
            storefront.home(api, cid)
            return True
        ensure_tables()
        parts = str(value).split(":")
        if parts[1] == "menu":
            show_menu(api, cid)
        elif parts[1] == "list" and len(parts) >= 4:
            try:
                page = int(parts[3]) if len(parts) > 3 else 0
            except Exception:
                page = 0
            show_list(api, cid, parts[2], page)
        elif parts[1] == "item" and len(parts) == 3:
            show_detail(api, cid, parts[2])
        elif parts[1] in ("edit", "icon", "reset", "hide", "back") and len(parts) == 3:
            token = parts[2]
            item = target(cid, token)
            if not item:
                show_menu(api, cid)
                return True
            kind, item_id, page = item
            if parts[1] == "edit":
                show_edit_prompt(api, cid, token, kind, item_id)
            elif parts[1] == "icon":
                show_edit_prompt(api, cid, token, kind, item_id, stage="icon")
            elif parts[1] == "reset":
                canonical = storefront.LEGACY.get(str(item_id), str(item_id))
                with storefront.db() as conn:
                    conn.execute("DELETE FROM product_text WHERE pid=? AND field IN ('name','category_name')",
                                 (canonical,))
                    conn.execute("DELETE FROM category_icons WHERE pid=?", (canonical,))
                    conn.execute("DELETE FROM ui_button_labels WHERE key=?", (canonical,))
                if canonical in storefront.G.get("PRODUCTS", {}):
                    storefront.G["PRODUCTS"][canonical]["custom_emoji_id"] = ""
                show_detail(api, cid, token)
            elif parts[1] == "hide":
                if kind in ("categories", "shop"):
                    hidden = category_hidden(item_id) if kind == "categories" else shop_hidden(item_id)
                    hidden_kind = "category" if kind == "categories" else "shop"
                    with storefront.db() as conn:
                        if hidden:
                            conn.execute("DELETE FROM owner_button_hidden WHERE kind=? AND item_id=?",
                                         (hidden_kind, str(item_id)))
                        else:
                            conn.execute("INSERT OR REPLACE INTO owner_button_hidden(kind,item_id,hidden) VALUES (?,?,1)",
                                         (hidden_kind, str(item_id)))
                elif kind not in ("home", "navigation", "sections"):
                    current = storefront.product_visible(item_id)
                    canonical = storefront.LEGACY.get(str(item_id), str(item_id))
                    with storefront.db() as conn:
                        conn.execute("INSERT OR REPLACE INTO product_visibility(pid,visible) VALUES (?,?)",
                                     (canonical, 0 if current else 1))
                show_detail(api, cid, token)
            elif parts[1] == "back":
                with storefront.db() as conn:
                    conn.execute("DELETE FROM admin_state WHERE cid=? AND action='owner_button_edit'", (cid,))
                show_list(api, cid, kind, page)
        return True

    storefront.owner_button_action = owner_button_action
    if not getattr(storefront, "_owner_button_message_installed", False):
        original_message_handler = storefront.handle_admin_text
        def owner_button_text_handler(api, message):
            if owner_button_message(api, message):
                return True
            return original_message_handler(api, message)
        storefront.handle_admin_text = owner_button_text_handler
        storefront._owner_button_message_installed = True
