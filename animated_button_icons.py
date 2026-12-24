"""Default icons for the store's Telegram keyboards."""

import re

# Decorative pictographs in button labels, including flag components and
# emoji sequence marks. Keep letters, digits, currency symbols and bidi marks.
_LABEL_EMOJI = re.compile(
    r'[\U0001f004-\U0001faff\U000e0020-\U000e007f'
    r'\u2194-\u2199\u21a9-\u21aa'
    r'\u231a-\u231b\u2328\u23e9-\u23fa\u25aa-\u25ab'
    r'\u25b6\u25c0\u25fb-\u25fe\u2600-\u26ff'
    r'\u2700-\u2712\u2714-\u27bf\u2b05-\u2b07'
    r'\u2b1b-\u2b1c\u2b50\u2b55][\ufe0e\ufe0f]?\u200d?'
    r'|(?<=[0-9*#])\ufe0f?\u20e3'
)


def clean_label(label):
    cleaned = _LABEL_EMOJI.sub('', label)
    if cleaned == label:
        return label
    return re.sub(r'[ \t]{2,}', ' ', cleaned).strip()

# Use Telegram's public custom emoji packs. select_animated checks the file
# type with Telegram before an icon from the catalogue is used.
CANDIDATES = {
    'start': ('5445284980978621387', '5264919878082509254'),
    'shop': ('5373052667671093676', '5431499171045581032'),
    'stock': ('5924720918826848520', '5258134813302332906'),
    'support': ('5886666250158870040', '5884179047482659474'),
    'wallet': ('5472363448404809929', '5769403330761593044'),
    'payment': ('5967548335542767952', '5927169041595634481'),
    'money': ('5811989245761426317', '5987880246865565644'),
    'home': ('5465226866321268133', '5416041192905265756'),
    'back': ('5877536313623711363', '5875082500023258804'),
    'next': ('5877468380125990242', '5832251986635920010'),
    'link': ('5877465816030515018', '5778168620278354602'),
    'shield': ('5926783847453692661', '5778423822940114949'),
    'language': ('5879585266426973039', '5447410659077661506'),
    'currency': ('5258296359907249075', '5402186569006210455'),
    'referrals': ('5963312935148195483', '5771755323572359189'),
    'document': ('5839323457015256759', '5877301185639091664'),
    'bell': ('5909201569898827582', '5942678061127306511'),
    'users': ('5915556996215476302', '5942877472163892475'),
    'view': ('5210956306952758910', '5960714428394507968'),
    'photo': ('5888799736508454231', '5886285363869126932'),
    'edit': ('5879841310902324730', '5395444784611480792'),
    'add': ('5877219383691972108', '5875019892284985369'),
    'folder': ('5875206779196935950', '5877443460725739250'),
    'coupon': ('5377599075237502153', '5418010521309815154'),
    'mail': ('5985817223749439505', '5967280668885913944'),
    'announce': ('5771695636411847302', '5771868281212245617'),
    'stats': ('5877485980901971030', '5875291072225087249'),
    'close': ('5778527486270770928', '5967355281057779430'),
    'confirm': ('5920052658743283381', '5843908536467198016'),
    'clock': ('5451732530048802485', '5985616167740379273'),
    'search': ('5874960879434338403', '5942826671290715541'),
    'popular': ('6008118472066732010', '6008104758236156926'),
    'help': ('5873121512445187130', '5897846616966041652'),
    'delete': ('5879896690210639947', '5841541824803509441'),
    'key': ('5330115548900501467', '6005570495603282482'),
    'robot': ('5931415565955503486', '5931614414351372818'),
    'settings': ('5877260593903177342', '5341715473882955310'),
    'gift': ('6032937473162614352', '5875180111744995604'),
    'palette': ('5814690801665446789', '5816705961666025146'),
    'keyboard': ('5472111548572900003', '5877396173135811032'),
    'refresh': ('5839200986022812209', '5877410604225924969'),
    'warning': ('5447644880824181073', '5881702736843511327'),
    'lock': ('5472308992514464048', '5832546462478635761'),
    'video': ('5373330964372004748', '5836749569014109509'),
    'sparkles': ('5472164874886846699', '5325547803936572038'),
}

LABEL_ICONS = (
    ('warning', ('⚠', 'إبلاغ عن مشكلة', 'report issue', 'غير متوفر', 'unavailable')),
    ('close', ('❌', '⏹', '🔕', 'إلغاء', 'cancel', 'إيقاف', 'stop ')),
    ('confirm', ('✅', 'تأكيد', 'confirm', 'حفظ', 'save', 'تحقّق')),
    ('home', ('🏠', 'الرئيسية', 'home')),
    ('back', ('↩', '⬅', 'رجوع', 'السابق', 'back', 'previous')),
    ('next', ('➡', 'التالي', 'next')),
    ('start', ('🚀', 'ابدأ', 'start')),
    ('support', ('💬', 'الدعم', 'support')),
    ('wallet', ('👛', 'المحفظة', 'محفظتي', 'حسابي', 'wallet', 'my account')),
    ('coupon', ('🎟', 'خصم', 'كوبون', 'coupon', 'discount')),
    ('currency', ('💱', 'العملة', 'عملة', 'currency', 'ريال سعودي', 'us dollar')),
    ('language', ('🌐', 'اللغة', 'عربي', 'english', 'language')),
    ('payment', ('💳', '🏦', 'الدفع', 'شراء', 'buy ', 'payment', 'transfer', 'تحويل')),
    ('money', ('💰', '💵', 'شحن', 'الرصيد', 'السعر', 'top up', 'balance', 'price')),
    ('stats', ('📊', 'الإحصائيات', 'statistics')),
    ('referrals', ('💎', 'الإحالات', 'referral')),
    ('shield', ('🛡', 'ضمان', 'warranty')),
    ('search', ('🔎', '🔍', 'بحث', 'search')),
    ('delete', ('🗑', 'حذف', 'إزالة', 'delete', 'remove')),
    ('bell', ('🔔', 'تنبيه', 'notify', 'alert')),
    ('users', ('👥', '👤', 'المستخدمين', 'مستخدمو', 'users', 'customers')),
    ('mail', ('✉', '📧', '📨', 'إيميل', 'ايميل', 'email', 'رسالة', 'message')),
    ('announce', ('📢', 'إعلان', 'مجتمع', 'قناة', 'broadcast', 'community')),
    ('photo', ('🖼', 'صورة', 'photo')),
    ('palette', ('🎨', 'أيقون', 'icon', 'لون')),
    ('keyboard', ('⌨', 'قائمة تيليجرام')),
    ('add', ('➕', 'إضافة', 'إنشاء', ' add', 'create')),
    ('edit', ('✏', '📝', '✍', 'تعديل', 'edit', 'rename')),
    ('view', ('👁', '👀', 'معاينة', 'preview', 'نشاط')),
    ('folder', ('📁', '🗂', 'الأقسام', 'قسم', 'categories', 'section')),
    ('stock', ('مخزون', 'التسليم', 'inventory', 'stock', 'delivery')),
    ('document', ('🧾', '📋', 'طلباتي', 'الطلبات', 'orders', 'details', 'التفاصيل')),
    ('popular', ('🔥', 'الأكثر مبيع', 'bestsellers')),
    ('help', ('❓', '💡', 'الأسئلة', 'faq', 'help', 'اقترح')),
    ('link', ('🔗', 'رابط', 'link')),
    ('key', ('🔑', 'api', 'مفاتيح', 'كود', 'code')),
    ('robot', ('🤖', 'chatgpt', 'حسابات ai')),
    ('clock', ('⏰', '⏳', 'دقيقة', 'ساعة', 'minutes', 'hours')),
    ('gift', ('🎁', 'العروض', 'promotions')),
    ('lock', ('🔐', '🔒', 'خاص', 'private')),
    ('video', ('📺', '🎬', 'iptv', 'youtube', 'netflix', 'capcut')),
    ('sparkles', ('claude', 'كلود')),
    ('refresh', ('🔄', 'تحديث', 'تجديد', 'refresh', 'renew')),
    ('settings', ('⚙', '🎛', 'الإعدادات', 'إعداد', 'settings', 'إدارة')),
    ('shop', ('🛍', '🛒', 'المتجر', 'المنتجات', 'products', 'store', 'shop')),
    ('stock', ('📦',)),
)

ROUTE_ICONS = {
    'enter_store': 'start', 'home': 'home', 'products': 'shop',
    'admin': 'settings', 'support': 'support', 'wallet': 'wallet',
    'wallet:topup': 'money', 'myorders': 'document', 'referrals': 'referrals',
    'ad:icons': 'palette', 'admin:icons': 'palette', 'admin:stats': 'stats',
    'settings:main': 'settings', 'coupon:*': 'coupon',
}
ACTION_ICONS = {
    'lang': 'language', 'setlang': 'language', 'currencyview': 'currency',
    'setcurrency': 'currency', 'category': 'folder', 'cat': 'folder',
    'item': 'stock', 'product': 'stock', 'options': 'stock', 'chooseqty': 'stock',
    'buy': 'payment', 'topup': 'money', 'broadcasttime': 'clock',
    'seticon': 'palette', 'txtedit': 'edit', 'txtpick': 'edit',
}


def select_animated(stickers):
    animated = {s['custom_emoji_id'] for s in stickers
                if s.get('custom_emoji_id') and (s.get('is_animated') or s.get('is_video'))}
    return {kind: icon for kind, ids in CANDIDATES.items()
            if (icon := next((candidate for candidate in ids if candidate in animated), None))}


def icon_kind(button):
    if button.get('pay'):
        return 'payment'
    label = button['text'].casefold().replace('\ufe0f', '').strip()
    route = button.get('callback_data', '')
    for kind, terms in LABEL_ICONS:
        if any(term in label for term in terms):
            return kind
    return ROUTE_ICONS.get(route) or ACTION_ICONS.get(route.partition(':')[0]) or (
        'link' if button.get('url') or button.get('web_app') else 'sparkles')


def map_buttons(markup, transform):
    for key in ('inline_keyboard', 'keyboard'):
        if key in markup:
            return dict(markup, **{key: [[transform(button) for button in row] for row in markup[key]]})
    return markup


def decorate(markup, icons):
    def decorate_button(button):
        if isinstance(button, str):
            button = {'text': button}
        icon = button.get('icon_custom_emoji_id')
        if not icon and icons:
            icon = icons.get(icon_kind(button)) or icons.get('sparkles')
        icon = button.get("icon_custom_emoji_id") or icons.get(icon_kind(button)) or icons.get("sparkles")
        result = dict(button, text=clean_label(button["text"]) or button["text"])
        if icon: result["icon_custom_emoji_id"] = icon
        if icon:
            result['icon_custom_emoji_id'] = icon
        return result

    return map_buttons(markup, decorate_button)


def without_icons(markup):
    def strip(button):
        if isinstance(button, dict) and 'icon_custom_emoji_id' in button:
            return {key: value for key, value in button.items() if key != 'icon_custom_emoji_id'}
        return button

    return map_buttons(markup, strip)
