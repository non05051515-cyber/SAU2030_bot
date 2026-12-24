"""Wholesale storefront navigation and owner-managed welcome content."""
from decimal import Decimal, ROUND_HALF_UP
import storefront as s

DEFAULTS = {
    'ar': '👋 <b>أهلًا بك في SOQID AI · SAU2030 DIGITAL</b>\n\n🤖 حسابات واشتراكات الذكاء الاصطناعي ومفاتيح API.\n\n🛍 اختر المنتج لعرض السعر والمخزون.\n📦 التسليم تلقائي بعد الدفع عند توفر المخزون.',
    'en': '👋 <b>Welcome to SOQID AI · SAU2030 DIGITAL</b>\n\n🤖 AI accounts, subscriptions and API keys.\n\n🛍 Choose a product to see its price and stock.\n📦 Delivery is automatic after payment when inventory is available.',
}

LABELS = {
    'ui_welcome': 'تعديل الرسالة الترحيبية',
    'ui_welcome_ar': 'تعديل النص العربي',
    'ui_welcome_en': 'تعديل النص الإنجليزي',
    'ui_welcome_photo': '🖼️ تغيير صورة الترحيب',
    'ui_welcome_remove': 'حذف صورة الترحيب',
    'ui_welcome_preview': 'معاينة رسالة الترحيب',
}

MAIN_A_BUTTONS = {'ui_store_premium': ('المتجر','Store'), 'ui_prices': ('قائمة الأسعار','Price list'), 'ui_transactions': ('المعاملات','Transactions'), 'ui_orders': ('طلباتي','My orders'), 'ui_profile': ('حسابي','My account'), 'ui_ai_keys': ('مفاتيح API','API keys'), 'ui_reviews': ('التقييمات','Reviews'), 'nav_back': ('رجوع','Back'), 'nav_main': ('الرئيسية','Home'), 'nav_refresh': ('تحديث','Refresh'),
    'ui_main_guide': ('🎬 شرح استخدام الموقع', '🎬 How to use the website'),
    'ui_open_store': ('🛍️ زيارة الموقع', '🛍️ Visit website'),
    'ui_start': ('🚀 ابدأ', '🚀 Start'),
    'ui_products': ('🛍️ المنتجات', '🛍️ Products'),
    'ui_volt': ('⚡ SAU2030 SUPPORT', '⚡ SAU2030 SUPPORT'),
    'ui_main_wallet': ('💳 المحفظة', '💳 Wallet'),
    'ui_account': ('👛 المحفظة', '👛 Wallet'),
    'ui_api': ('🔗 API', '🔗 API'),
    'ui_warranty': ('🛡️ الضمان', '🛡️ Warranty'),
    'ui_language': ('🌐 اللغة', '🌐 Language'),
    'ui_currency': ('💱 العملة', '💱 Currency'),
    'ui_referrals': ('💎 الإحالات', '💎 Referrals'),
    'ui_main_referrals': ('💎 الإحالات', '💎 Referrals'),
    'ui_main_support': ('🆘 الدعم', '🆘 Support'),
    'ui_main_settings': ('⚙️ الإعدادات', '⚙️ Settings'),
    'ui_main_terms': ('🛡️ شروط الاستخدام', '🛡️ Terms of Use'),
    'ui_main_owner': ('⚙️ لوحة المالك', '⚙️ Owner Panel'),
    'ui_chatgpt': ('🤖 التحدث مع ChatGPT', '🤖 Chat with ChatGPT'),
    'ui_admin': ('🧾 لوحة الطلبات', '🧾 My orders'),
}

SHOP_BUTTONS = {
    'ui_shop_search': ('🔍 ابحث عن المنتجات', '🔍 Search products'),
    'ui_shop_available': ('✅ المتوفر', '✅ Available'),
    'shop_all_products': ('🛍️ جميع المنتجات', '🛍️ All products'),
}


def register_menu_labels():
    for key, (ar, en) in MAIN_A_BUTTONS.items():
        s.UI_ICON_LABELS.setdefault(key, ar + ' / ' + en)
    for key, (ar, en) in SHOP_BUTTONS.items():
        s.UI_ICON_LABELS.setdefault(key, ar + ' / ' + en)


def settings():
    with s.db() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS welcome_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        return dict(conn.execute('SELECT key,value FROM welcome_settings'))


def save(key, value):
    settings()
    with s.db() as conn:
        conn.execute('INSERT OR REPLACE INTO welcome_settings VALUES (?,?)', (key, value))


def button(key, action):
    return s.btn(s.ui_label(key, LABELS[key]), action, s.ui_icon(key))


def home_button(cid, key, ar, en, action, style=None):
    default = s.tr(cid, ar, en)
    s.UI_ICON_LABELS.setdefault(key, f'{ar} / {en}')
    return s.btn(s.ui_label(key, default), action, s.ui_icon(key), style=style)


def home_web_app_button(cid, key, ar, en, url):
    default = s.tr(cid, ar, en)
    s.UI_ICON_LABELS.setdefault(key, f'{ar} / {en}')
    button = {'text': s.ui_label(key, default), 'web_app': {'url': url}, 'style': 'success'}
    icon = s.ui_icon(key)
    if icon:
        button['icon_custom_emoji_id'] = icon
    return button


def _shop_edit_keys():
    import merchant_catalog as mc
    keys = ['ui_shop_search', 'ui_shop_available']
    for category in list(mc.ai_catalog()) + list(mc.catalog()):
        if category not in keys:
            keys.append(category)
        default = mc.category_name(s.G.get('ADMIN_ID'), category)
        s.UI_ICON_LABELS.setdefault(category, default + ' / ' + default)
    if 'shop_all_products' not in keys:
        keys.append('shop_all_products')
    return keys


def _button_catalog(kind, cid):
    register_menu_labels()
    if kind == 'mainA':
        return [(key, s.ui_label(key, s.tr(cid, *labels)))
                for key, labels in MAIN_A_BUTTONS.items()]
    import merchant_catalog as mc
    specs = []
    for key in _shop_edit_keys():
        labels = SHOP_BUTTONS.get(key)
        default = s.tr(cid, *labels) if labels else mc.category_name(cid, key)
        specs.append((key, s.ui_label(key, default)))
    return specs


def _menu_edit_panel(api, cid, kind):
    specs = _button_catalog(kind, cid)
    title = ('🧭 <b>القائمة الرئيسية A</b> — ابحث عن الزر أو اختره من القائمة.'
             if kind == 'mainA' else
             '🛍️ <b>صفحة المنتجات والأقسام</b> — ابحث عن الزر أو اختره من القائمة.')
    rows = [[s.btn('🔍 البحث عن زر بالاسم', 'buttonmenu:search:' + kind)]]
    rows.extend([[s.btn(label, 'buttonmenu:choose:' + kind + ':' + key)]
                 for key, label in specs])
    rows.append([s.btn('↩️ رجوع لإدارة الأسماء والأيقونات', 'admin:buttonlabels')])
    return s.send(api, cid, title, s.kb(rows))


def _menu_button_options(api, cid, kind, key):
    labels = dict(_button_catalog(kind, cid))
    if key not in labels:
        return _menu_edit_panel(api, cid, kind)
    return s.send(api, cid, '⚙️ <b>' + s.esc(labels[key]) + '</b>\nاختر ما تريد تعديله:',
        s.kb([[s.btn('✏️ تعديل الاسم', 'buttonlabel:' + key)],
              [s.btn('🎨 إضافة / تغيير الأيقونة', 'seticon:' + key)],
              [s.btn('↩️ رجوع للقائمة', 'buttonmenu:' + kind)]]))


def _start_button_search(api, cid, kind):
    if cid != s.G.get('ADMIN_ID'):
        return
    with s.db() as conn:
        conn.execute('INSERT OR REPLACE INTO admin_state VALUES (?,?,?)',
                     (cid, 'button_search', kind))
    return s.send(api, cid, '🔍 أرسل اسم الزر الذي تبحث عنه. يمكنك كتابة جزء من الاسم.',
                  s.kb([[s.btn('❌ إلغاء', 'buttonmenu:' + kind)]]))


def _receive_button_search(api, message):
    cid = message.get('chat', {}).get('id')
    if cid != s.G.get('ADMIN_ID'):
        return False
    with s.db() as conn:
        row = conn.execute("SELECT value FROM admin_state WHERE cid=? AND action='button_search'",
                           (cid,)).fetchone()
    if not row:
        return False
    query = (message.get('text') or '').strip()
    with s.db() as conn:
        conn.execute("DELETE FROM admin_state WHERE cid=? AND action='button_search'", (cid,))
    kind = row[0] if row[0] in ('mainA', 'shopA') else 'mainA'
    if query.startswith('/') or not query:
        _menu_edit_panel(api, cid, kind)
        return True
    matches = [(key, label) for key, label in _button_catalog(kind, cid)
               if query.casefold() in label.casefold()]
    rows = [[s.btn(label, 'buttonmenu:choose:' + kind + ':' + key)]
            for key, label in matches[:30]]
    if not rows:
        s.send(api, cid, 'لم أجد زرًا بهذا الاسم. جرّب كلمة أقصر.',
               s.kb([[s.btn('🔍 بحث جديد', 'buttonmenu:search:' + kind)],
                     [s.btn('↩️ رجوع', 'buttonmenu:' + kind)]]))
        return True
    rows.append([s.btn('🔍 بحث جديد', 'buttonmenu:search:' + kind)])
    rows.append([s.btn('↩️ رجوع', 'buttonmenu:' + kind)])
    s.send(api, cid, 'اختر الزر المطلوب لتظهر خيارات تعديل الاسم والأيقونة:', s.kb(rows))
    return True


def show(api, cid):
    s.reset_navigation_state(cid)
    values = settings()
    lang = s.prefs(cid)[0]
    balance = s.wallet_balance(cid).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    text = values.get(lang, DEFAULTS[lang]).rstrip() + '\n\n' + s.tr(
        cid, f'💳 رصيدك الحالي: <b>{balance:.2f} ر.س</b>', f'💳 Your balance: <b>{balance:.2f} SAR</b>')
    rows = [
        [home_button(cid, 'ui_store_premium', 'المتجر', 'Store', 'merchant:shop', style='success')],
        [home_button(cid, 'ui_prices', 'قائمة الأسعار', 'Price list', 'merchant:shop'),
         home_button(cid, 'ui_main_wallet', 'شراء نقاط', 'Buy points', 'wallet')],
        [home_button(cid, 'ui_transactions', 'المعاملات', 'Transactions', 'wallet'), home_button(cid, 'ui_orders', 'طلباتي', 'My orders', 'myorders'), home_button(cid, 'ui_profile', 'حسابي', 'My account', 'profile', style='success')], [home_button(cid, 'ui_main_referrals', '🌟 الإحالات', '🌟 Referrals', 'referrals'),
         ],
        [home_button(cid, 'ui_ai_keys', 'مفاتيح API', 'API keys', 'merchant:aikeys', style='success')],
        [home_button(cid, 'ui_main_referrals', 'إحالة', 'Referral', 'referrals')],
        [home_button(cid, 'ui_reviews', 'التقييمات', 'Reviews', 'support'), home_button(cid, 'ui_warranty', 'الضمان', 'Warranty', 'support'), home_button(cid, 'ui_main_support', 'الدعم', 'Support', 'support', style='danger')],
        [home_button(cid, 'ui_language', 'اللغة', 'Language', 'settings:lang', style='primary')], [home_web_app_button(cid, 'ui_open_store', 'الموقع الرسمي', 'Official site', 'https://soqid.app')],
    ]
    if cid == s.G.get('ADMIN_ID'):
        rows.append([home_button(cid, 'ui_main_owner', '⚙️ لوحة المالك', '⚙️ Owner Panel', 'admin', style='primary')])
        rows.append([home_button(cid, 'ui_welcome_photo', '🖼️ تغيير صورة الترحيب', '🖼️ Change welcome image', 'welcome:photo', style='primary')])
    keyboard = s.kb(rows)
    text = '''💎✨ <b>SOQID | سوقيد</b> ✨💎
🛍️ <b>متجرك الرقمي الفخم</b>
━━━━━━━━━━━━━━
''' + text + '''
📢 قناة الإعلانات: @SAU2030_k
🌐 الموقع الرسمي: soqid.app
━━━━━━━━━━━━━━'''; title = 'SOQID | سوقيد'
    photo = values.get('cover_photo')
    if photo:
        sent = None
        if len(text) <= 900 and int(values.get('length_' + lang, '200')) <= 1024:
            try:
                sent = api.call('sendPhoto', chat_id=cid, photo=photo, caption=text,
                                parse_mode='HTML', reply_markup=keyboard)
            except Exception:
                sent = None
        if not sent:
            try:
                api.call('sendPhoto', chat_id=cid, photo=photo, caption=title)
            except Exception:
                pass
            try:
                sent = s.card(api, cid, 'assets/soqid_bot_design_03_synthwave.png', title, text, keyboard)
            except Exception:
                sent = s.send(api, cid, text, keyboard)
    else:
        sent = s.card(api, cid, 'assets/soqid_bot_design_03_synthwave.png', title, text, keyboard)
    return sent


SECTIONS = {
    'ai': ('🤖 الذكاء الاصطناعي', '🤖 Artificial intelligence'),
    'computer': ('💻 الكمبيوتر والبرامج', '💻 Computer & software'),
    'design': ('🎨 التصميم والمونتاج', '🎨 Design & video'),
    'entertainment': ('🎬 الترفيه', '🎬 Entertainment'),
    'other': ('📦 خدمات أخرى', '📦 Other services'),
}
CATEGORY_SECTIONS = {
    'chatgpt': 'ai', 'claude': 'ai', 'gemini': 'ai', 'grok': 'ai',
    'computer': 'computer', 'canva': 'design', 'capcut': 'design',
    'pandora_capcut': 'design', 'youtube': 'entertainment',
    'netflix': 'entertainment', 'iptv': 'entertainment',
}
KEYWORDS = {
    'ai': ('chatgpt', 'claude', 'gemini', 'grok', 'perplexity', 'ذكاء اصطناعي', 'ذكاء إصطناعي'),
    'computer': ('windows', 'office', 'microsoft', 'computer', 'vpn', 'antivirus', 'كمبيوتر', 'ويندوز', 'أوفيس'),
    'design': ('canva', 'capcut', 'adobe', 'design', 'تصميم', 'مونتاج'),
    'entertainment': ('youtube', 'netflix', 'iptv', 'ترفيه', 'شاهد'),
}
PAGE_SIZE = 12


def category_section(pid, name):
    if pid in CATEGORY_SECTIONS:
        return CATEGORY_SECTIONS[pid]
    label = (pid + ' ' + name).casefold()
    return next((section for section, terms in KEYWORDS.items() if any(term in label for term in terms)), 'other')


def catalog_groups(cid):
    from product_order import _ordered

    groups = {section: [] for section in SECTIONS}
    for scope, route in (('category', 'product:'), ('direct', 'options:')):
        for pid in _ordered(s, scope):
            label = s.name(pid, cid)
            group = category_section(pid, label)
            groups[group].append((label, route + pid))
    return groups


def section_button(cid, section):
    style = 'primary' if section in ('ai', 'design') else 'success' if section == 'computer' else None
    return s.btn(s.tr(cid, *SECTIONS[section]), 'wholesale:' + section, style=style)


def wholesale_home(api, cid):
    body = s.tr(
        cid,
        '<b>SAU2030 DIGITAL</b>\nمورد اشتراكات ومنتجات رقمية للتجّار وأصحاب البوتات.\n\nاختر قسمًا للاطلاع على الباقات والأسعار والتوفر.',
        '<b>SAU2030 DIGITAL</b>\nDigital subscriptions and products for merchants and bot owners.\n\nChoose a department to see plans, prices and availability.',
    )
    groups = catalog_groups(cid)
    rows = [[section_button(cid, 'ai'), section_button(cid, 'computer')]]
    other = [section_button(cid, key) for key in ('design', 'entertainment', 'other') if groups[key]]
    rows.extend([other[index:index + 2] for index in range(0, len(other), 2)])
    rows.extend([
        [s.btn(s.tr(cid, '💳 رصيدي', '💳 My balance'), 'wallet', style='success'),
         s.btn(s.tr(cid, '➕ شحن الرصيد', '➕ Top up'), 'wallet:topup')],
        [s.btn(s.tr(cid, '💬 الدعم وطلبات الجملة', '💬 Support & bulk orders'), 'support', style='primary')],
        [s.btn(s.tr(cid, 'الإحالات', 'Referrals'), 'referrals'),
         s.btn(s.tr(cid, 'المجتمع', 'Community'), 'community')],
        [s.btn(s.tr(cid, 'الإبلاغ عن مشكلة', 'Report an issue'), 'support'),
         s.btn(s.tr(cid, 'العملة', 'Currency'), 'settings:currency')],
        [s.btn('العربية / English', 'settings:lang')],
    ])
    if cid == s.G['ADMIN_ID']:
        rows.append([s.btn('لوحة الطلبات', 'admin', style='primary')])
    return s.send(api, cid, body, s.kb(rows))


def wholesale_section(api, cid, section, page):
    items = catalog_groups(cid)[section]
    last = max(0, (len(items) - 1) // PAGE_SIZE)
    page = min(max(0, page), last)
    rows = [[s.btn(label, callback, style='primary')] for label, callback in items[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]]
    if last:
        pages = []
        if page:
            pages.append(s.btn(s.tr(cid, 'السابق', 'Previous'), f'wholesale:{section}:{page - 1}'))
        if page < last:
            pages.append(s.btn(s.tr(cid, 'التالي', 'Next'), f'wholesale:{section}:{page + 1}'))
        rows.append(pages)
    rows.append([s.btn(s.tr(cid, 'الأقسام', 'Departments'), 'home')])
    title = '<b>' + s.esc(s.tr(cid, *SECTIONS[section])) + '</b>'
    note = s.tr(cid, 'اختر المنتج لعرض الباقات والسعر.', 'Choose a product to see its plans and price.') if items else s.tr(cid, 'ما فيه منتجات معروضة في هذا القسم حاليًا.', 'There are no listings in this department yet.')
    return s.send(api, cid, title + '\n\n' + note, s.kb(rows))


def wholesale_action(api, cid, value):
    if value in ('products', 'enter_store', 'home'):
        wholesale_home(api, cid)
        return True
    if value.startswith('wholesale:'):
        _, _, selector = value.partition(':')
        section, _, page = selector.partition(':')
        if section in SECTIONS and (not page or page.isdecimal() and len(page) <= 4):
            wholesale_section(api, cid, section, int(page or '0'))
        else:
            wholesale_home(api, cid)
        return True
    return False


def menu(api, cid):
    if cid != s.G['ADMIN_ID']:
        return
    with s.db() as conn:
        conn.execute("DELETE FROM admin_state WHERE cid=? AND action IN ('welcome_text','welcome_photo')", (cid,))
    rows = [[button('ui_welcome_ar', 'welcome:text:ar'), button('ui_welcome_en', 'welcome:text:en')],
            [button('ui_welcome_photo', 'welcome:photo')]]
    if settings().get('cover_photo') != '':
        rows.append([button('ui_welcome_remove', 'welcome:remove')])
    rows += [[button('ui_welcome_preview', 'welcome:preview')], [s.btn('↩️ لوحة الإدارة', 'admin')]]
    return s.send(api, cid, '👋 <b>الرسالة الترحيبية</b>\n\nعدّل النص الذي يظهر فوق زر ابدأ، أو أضف صورة ترحيبية.\nيمكنك استخدام الأسطر والأيقونات المتحركة.', s.kb(rows))


def receive(api, message):
    if _receive_button_search(api, message):
        return True
    cid = message.get('chat', {}).get('id')
    if cid != s.G['ADMIN_ID']:
        return False
    with s.db() as conn:
        row = conn.execute("SELECT action,value FROM admin_state WHERE cid=? AND action IN ('welcome_text','welcome_photo')", (cid,)).fetchone()
    if not row:
        return False
    text = (message.get('text') or '').strip()
    if text.startswith('/') or text in s.G.get('MENU', {}):
        with s.db() as conn:
            conn.execute('DELETE FROM admin_state WHERE cid=?', (cid,))
        return False
    if row[0] == 'welcome_photo':
        photos = message.get('photo') or []
        if not photos or not photos[-1].get('file_id'):
            s.send(api, cid, 'أرسل الصورة كصورة في تيليجرام.', s.kb([[s.btn('إلغاء', 'welcome:menu')]]))
            return True
        save('cover_photo', photos[-1]['file_id'])
    else:
        length = len(text.encode('utf-16-le')) // 2
        if not text or length > 1500:
            s.send(api, cid, 'أرسل نصًا غير فارغ حتى 1500 حرف.', s.kb([[s.btn('إلغاء', 'welcome:menu')]]))
            return True
        save(row[1], s.description_message_html(message, text))
        save('length_' + row[1], str(length))
    s.send(api, cid, '✅ تم حفظ الرسالة الترحيبية.' if row[0] == 'welcome_text' else '✅ تم حفظ صورة الترحيب.')
    menu(api, cid)
    return True


def install(namespace):
    old_action = namespace['action']
    old_receipt = namespace['handle_receipt']
    s.UI_ICON_LABELS.update(LABELS)
    register_menu_labels()

    old_menu = s.menu
    def editable_reply_menu(cid=0):
        markup = old_menu(cid)
        rows = [list(row) for row in markup.get('keyboard', [])]
        # Stable rows from storefront.menu + ChatGPT extension:
        # start/products/support; wallet/API/warranty; language/currency;
        # referrals; ChatGPT; and owner-only orders.
        row_keys = [
            ['ui_start', 'ui_products', 'ui_volt'],
            ['ui_account', 'ui_api', 'ui_warranty'],
            ['ui_language', 'ui_currency'],
            ['ui_referrals'],
            ['ui_chatgpt'],
        ]
        menu_map = s.G.setdefault('MENU', {})
        for ri, keys in enumerate(row_keys):
            if ri >= len(rows):
                continue
            for ci, key in enumerate(keys):
                if ci >= len(rows[ri]):
                    continue
                button = rows[ri][ci]
                ar, en = MAIN_A_BUTTONS[key]
                default = s.tr(cid, ar, en)
                # Preserve legacy action lookup before replacing visible text.
                action_value = menu_map.get(button.get('text', ''))
                if action_value is not None:
                    label = s.ui_label(key, default)
                    menu_map[label] = action_value
                    button['text'] = label
                    icon = s.ui_icon(key)
                    if icon:
                        button['icon_custom_emoji_id'] = icon
        # On owner menu the final row is the existing orders button.
        if cid == s.G.get('ADMIN_ID') and rows and len(rows[-1]) == 1:
            button = rows[-1][0]
            old_text = button.get('text', '')
            action_value = menu_map.get(old_text)
            if action_value is not None:
                label = s.ui_label('ui_admin', s.tr(cid, *MAIN_A_BUTTONS['ui_admin']))
                menu_map[label] = action_value
                button['text'] = label
                icon = s.ui_icon('ui_admin')
                if icon:
                    button['icon_custom_emoji_id'] = icon
        markup['keyboard'] = rows
        return markup
    s.menu = editable_reply_menu

    old_button_labels = s.admin_button_labels
    def button_labels_with_sections(api, cid):
        result = old_button_labels(api, cid)
        if cid == s.G.get('ADMIN_ID'):
            s.send(api, cid, '🧩 <b>إدارة القوائم الجديدة</b>\nاختر مجموعة الأزرار التي تريد تعديل أسمائها أو أيقوناتها المتحركة.',
                   s.kb([[s.btn('🧭 القائمة الرئيسية A', 'buttonmenu:mainA')],
                         [s.btn('🛍️ صفحة المنتجات والأقسام', 'buttonmenu:shopA')]]))
        return result
    s.admin_button_labels = button_labels_with_sections

    def main_button_editor(api, cid):
        if cid != s.G.get('ADMIN_ID'):
            return s.home(api, cid)
        return _menu_edit_panel(api, cid, 'mainA')

    # Route the existing homepage-button editor entry to the searchable editor.
    s.admin_main_button_customizer = main_button_editor
    namespace['admin_main_button_customizer'] = main_button_editor

    def action(api, cid, value):
        if value in ('iconmenu:mainbuttons', 'admin:mainbuttons'):
            if cid == s.G.get('ADMIN_ID'):
                return _menu_edit_panel(api, cid, 'mainA')
        if value.startswith('buttonmenu:'):
            if cid != s.G.get('ADMIN_ID'):
                return
            parts = value.split(':')
            if len(parts) == 2 and parts[1] in ('mainA', 'shopA'):
                return _menu_edit_panel(api, cid, parts[1])
            if len(parts) == 3 and parts[1] == 'search' and parts[2] in ('mainA', 'shopA'):
                return _start_button_search(api, cid, parts[2])
            if len(parts) == 4 and parts[1] == 'choose' and parts[2] in ('mainA', 'shopA'):
                return _menu_button_options(api, cid, parts[2], parts[3])
            return _menu_edit_panel(api, cid, 'mainA')
        if value == 'store:terms':
            return s.send(api, cid, s.tr(
                cid,
                '📜 <b>سياسة SOQID AI</b>\n\nتوضح هذه السياسة آلية الشراء والدعم للمنتجات الرقمية. تختلف المواصفات ومدة الضمان بحسب صفحة كل منتج.\n\n<b>1. قبل الشراء</b>\nيرجى مراجعة وصف المنتج والسعر والمدة وطريقة التسليم والتوفر والضمان قبل الدفع.\n\n<b>2. الإلغاء واسترداد المبالغ</b>\n• يُستخدم رصيد المحفظة للشراء داخل SOQID AI، ولا يُسحب نقدًا تلقائيًا.\n• إذا لم يُنفذ الطلب أو كان لديك رصيد غير مستخدم، تواصل مع الدعم لمراجعة الحالة ومعالجتها وفق الأنظمة وشروط وسيلة الدفع.\n• يمكن طلب فسخ العقد خلال 7 أيام من استلام المنتج أو التعاقد على الخدمة إذا لم تستخدم المنتج أو تستفد من الخدمة أو تحصل على منفعة منها، متى انطبقت الشروط النظامية ولم ينطبق استثناء. بعد الاستخدام أو الاستفادة، لا يُقبل الإلغاء لمجرد تغيير الرأي أو اختيار منتج بالخطأ، مع مراعاة بقية الحقوق النظامية.\n• عند استحقاق رد مبلغ، تتم المعالجة بالطريقة المناسبة نظامًا. ولا يُحوّل المبلغ إلى رصيد متجر إلا بعد موافقتك.\n\n<b>3. الضمان ومعالجة المشكلات</b>\n• يسري الضمان على المنتجات التي تذكر صفحة المنتج وجود ضمان لها، ووفق المدة والشروط الموضحة فيها.\n• إذا واجهت مشكلة خلال مدة الضمان، أرسل رقم الطلب وتفاصيل المشكلة إلى الدعم ليتحقق منها.\n• عند ثبوت المشكلة المشمولة بالضمان، نعمل على إصلاحها أو استبدال المنتج أو معالجة المبلغ بما يتناسب مع الحالة والأنظمة. ويكون رصيد المحفظة خيارًا بموافقتك.\n• المنتجات التي لا تذكر ضمانًا لا تشمل ضمانًا إضافيًا من المتجر، دون الإخلال بأي حقوق نظامية واجبة.\n\n<b>4. مسؤولية العميل والتواصل</b>\nاختيار المنتج ومراجعة تفاصيله قبل الدفع مسؤولية العميل. يرجى التعامل باحترام مع فريق الدعم؛ وتُراجع الطلبات والشكاوى بموضوعية، ولا تسقط الحقوق النظامية بسبب أسلوب التواصل.\n\n<b>5. الموافقة</b>\nبإتمام الشراء بعد إتاحة هذه السياسة، تقرّ باطلاعك عليها. ولا تنتقص هذه السياسة من أي حق مقرر لك بموجب الأنظمة المعمول بها.\n\nللدعم: @SOQIDai',
                '📜 <b>SOQID AI Policy</b>\n\nThis policy explains how purchases and support work for digital products. Product features and warranty periods vary; check each product page for details.\n\n<b>1. Before purchasing</b>\nPlease review the product description, price, duration, delivery method, availability, and warranty before payment.\n\n<b>2. Cancellations and refunds</b>\n• Wallet balance is for purchases within SOQID AI and is not automatically withdrawable as cash.\n• If an order has not been fulfilled or you have unused balance, contact Support so we can review the case under applicable rules and payment-provider terms.\n• You may request to cancel within 7 days of receiving a product or entering into a service contract if you have not used the product, benefited from the service, or otherwise received a benefit, where the legal conditions apply and no exception applies. After use or benefit, cancellation is not accepted solely because you changed your mind or selected the wrong product, subject to your other legal rights.\n• If a refund is due, it will be handled through the method appropriate under applicable rules. Store credit will be used only with your consent.\n\n<b>3. Warranty and issue resolution</b>\n• A warranty applies when the product page explicitly states one, subject to the listed period and conditions.\n• If an issue occurs during the warranty period, send Support your order number and a description of the issue for review.\n• If the issue is covered, we will work to resolve it, replace the product, or otherwise handle the amount as appropriate to the case and applicable rules. Wallet credit is an option only with your consent.\n• Products without a stated warranty do not include an additional store warranty, without affecting any mandatory legal rights.\n\n<b>4. Customer responsibility and communication</b>\nCustomers are responsible for selecting the product and reviewing its details before payment. Please communicate respectfully with Support. Requests and complaints are reviewed objectively, and legal rights are not forfeited because of the way a customer communicates.\n\n<b>5. Acceptance</b>\nBy completing a purchase after this policy is made available, you acknowledge that you had the opportunity to review it. This policy does not limit any rights provided by applicable law.\n\nSupport: @SOQIDai'))
        if value == 'store:guide':
            return s.send(api, cid, s.tr(
                cid,
                '🎬 <b>شرح استخدام متجر SOQID</b>\n\n<b>1. الدخول إلى المتجر</b>\nافتح المتجر من بوت SOQID داخل تيليجرام؛ لا تحتاج إلى إنشاء حساب أو إدخال بريد إلكتروني. سيتعرّف المتجر على حسابك تلقائيًا لتتمكن من الشراء ومتابعة طلباتك. يمكنك فتح soqid.app من المتصفح للتصفح فقط.\n\n<b>2. تصفّح المنتجات والعروض</b>\nتصفّح أقسام ChatGPT وClaude وGemini وCapCut وCanva وGrok وManus وMuse AI وCodex وMS Office وAdobe، أو اطّلع على عروض اليوم. استخدم تبويبات المنتجات والعروض والمفضلة والإعلانات. تعرض بطاقة المنتج سعره والخصم والكمية المتاحة، ويمكنك حفظ المنتجات في المفضلة. ومن الشريط العلوي يمكنك تغيير اللغة والعملة والوضع الليلي أو النهاري ومراجعة رصيدك.\n\n<b>3. شحن الرصيد</b>\nمن تبويب المحفظة اختر «شحن الرصيد». طرق الشحن المتاحة حاليًا: USDT عبر BEP20 أو TRC20، وBinance Pay، وBybit، ونجوم تيليجرام. كما يتوفر التحويل عبر UrPay. Visa وApple Pay قريبًا. تُضاف التحويلات خلال 5 دقائق كحد أقصى، وقد تتطلب بعض الطرق إرسال الإيصال إلى الدعم.\n\n<b>4. إتمام الطلب واستلامه</b>\nافتح منتجًا متوفرًا، واقرأ الوصف ومدة الضمان، ثم حدّد الكمية وأدخل كوبون الخصم إن توفر. اضغط «شراء» ليُخصم المبلغ من رصيدك. ستجد طلبك وتفاصيله في تبويب «طلباتي».\n\n<b>5. الدعم والتواصل</b>\nالدعم الفني: @SOQIDai\nقناة العروض والأخبار: @SOQIDStore\nلا يتوفر استرداد بعد تسليم المنتج.',
                '🎬 <b>SOQID Store Guide</b>\n\n<b>1. Opening the store</b>\nOpen the store from the SOQID bot in Telegram. No account or email registration is needed. The store recognizes your Telegram account automatically, so you can shop and track your orders. You can visit soqid.app in a regular browser for browsing only.\n\n<b>2. Browsing products and deals</b>\nBrowse ChatGPT, Claude, Gemini, CapCut, Canva, Grok, Manus, Muse AI, Codex, MS Office, and Adobe, or check Today’s Deals. Use the Products, Deals, Favorites, and Ads tabs. Each product card shows its price, discount, and available quantity. You can save products to Favorites. Use the top bar to change the language, currency, or light/dark mode, and to check your balance.\n\n<b>3. Adding balance</b>\nOpen Wallet and choose “Top up balance.” Current methods include USDT via BEP20 or TRC20, Binance Pay, Bybit, and Telegram Stars. UrPay bank transfer is also available. Visa and Apple Pay are coming soon. Transfers are credited within 5 minutes at most; some methods may require you to send the receipt to Support.\n\n<b>4. Placing and receiving an order</b>\nOpen an available product, review its description and warranty, choose the quantity, and enter a discount coupon if available. Tap “Buy” to pay from your balance. Your order and its details will appear in the “My Orders” tab.\n\n<b>5. Support and contact</b>\nSupport: @SOQIDai\nDeals and news channel: @SOQIDStore\nRefunds are not available after a product has been delivered.'))
        if wholesale_action(api, cid, value):
            return
        if value.startswith('welcome:') or value == 'admin:welcome':
            if cid != s.G['ADMIN_ID']:
                return
            s.reset_navigation_state(cid)
            if value in ('admin:welcome', 'welcome:menu'):
                return menu(api, cid)
            if value == 'welcome:preview':
                show(api, cid)
                return menu(api, cid)
            if value == 'welcome:remove':
                save('cover_photo', '')
                s.send(api, cid, '✅ تم حذف صورة الترحيب.')
                return menu(api, cid)
            if value in ('welcome:text:ar', 'welcome:text:en', 'welcome:photo'):
                photo = value == 'welcome:photo'
                lang = value.rsplit(':', 1)[-1]
                with s.db() as conn:
                    conn.execute('INSERT OR REPLACE INTO admin_state VALUES (?,?,?)',
                                 (cid, 'welcome_photo' if photo else 'welcome_text', '' if photo else lang))
                prompt = 'أرسل صورة الترحيب الآن.' if photo else 'أرسل نص الترحيب الجديد ' + ('بالعربية' if lang == 'ar' else 'بالإنجليزية') + ' (حتى 1500 حرف).'
                return s.send(api, cid, prompt, s.kb([[s.btn('إلغاء', 'welcome:menu')]]))
            return menu(api, cid)
        if cid == s.G['ADMIN_ID']:
            with s.db() as conn:
                conn.execute("DELETE FROM admin_state WHERE cid=? AND action IN ('welcome_text','welcome_photo')", (cid,))
        return old_action(api, cid, value)

    def receipt(api, message):
        return receive(api, message) or old_receipt(api, message)

    # Keep one canonical home screen. The old wholesale landing page is only the Products destination.
    s.start = show
    s.home = show
    s.products = wholesale_home
    namespace.update(show_start=show, show_home=show, show_products=wholesale_home,
                     action=action, handle_action=action, handle_receipt=receipt)
