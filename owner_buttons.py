"""Owner-only editing of Telegram button captions and icons, independent of routing."""
from collections import OrderedDict
from hashlib import sha256
import json
import re
import secrets
import threading
import time

import animated_button_icons as emoji

TITLES = {'e': 'تعديل التحكم', 'i': 'إضافة أيقونة لأي زر', 'n': 'إضافة أو تعديل اسم زر'}
GROUPS = {'h': 'الرئيسية', 'f': 'المجلدات', 'p': 'المنتجات', 'v': 'التنقل',
          'k': 'لوحة المفاتيح', 'r': 'أزرار أخرى', 'w': 'أزرار الدفع'}
PAGE = 16
STATE = 'edit_inline_button'
_recent = {}
_lock = threading.Lock()
_overrides = {}


def install(s):
    global _overrides
    with s.db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS inline_button_edits(
            key TEXT PRIMARY KEY, label TEXT, icon TEXT)""")
        _overrides = {key: (name, icon) for key, name, icon in
                      db.execute('SELECT key,label,icon FROM inline_button_edits')}


def controls(s, cid):
    if not cid or cid != s.G.get('ADMIN_ID'):
        return []
    return [[dict(s.btn('📊 لوحة التحكم', 'dash:home', style='primary'), _edit_key='owner_dashboard')],
            [dict(s.btn('🎛️ تعديل التحكم', 'ob:menu', style='primary'), _edit_key='owner_controls')]]


def display_name(key, default):
    return _overrides.get(key, (None, None))[0] or default


def store_edit(s, cid, key, name, icon):
    with s.db() as db:
        db.execute('INSERT OR REPLACE INTO inline_button_edits VALUES (?,?,?)', (key, name, icon))
        db.execute('DELETE FROM admin_state WHERE cid=? AND action=?', (cid, STATE))
    _overrides[key] = (name, icon)


def token(key):
    return sha256(key.encode()).hexdigest()[:20]


def identify(button):
    if button.get('_edit_key'):
        return button['_edit_key']
    route = button.get('callback_data') or ''
    if route.startswith('ob:') or route == 'admin':
        return None
    if route.startswith('miniinfo:'):
        return 'mini:' + route.split(':')[1]
    if route.startswith(('item:', 'options:')):
        return 'prod:' + route.split(':', 1)[1]
    if route.startswith('merchant:section:') and route.endswith(':0'):
        return 'section:' + route.split(':')[2]
    # Other inline buttons, including URL and Web App buttons. Never store the URL
    # or callback payload in the picker. Distinct captions may share a callback.
    destination = route or button.get('url') or (button.get('web_app') or {}).get('url', '')
    return 'other:' + token(str(destination) + '\0' + button['text'])


def apply_edit(button, key):
    name, icon = _overrides.get(key, (None, None))
    if name:
        old = button['text']
        if key == 'nav_page':
            name += ' ' + old
        if key.startswith('prod:') and ' · ' in old and ' | ' not in old:
            # The catalogue appends the unit price and live stock after the name.
            fields = old.rsplit(' · ', 2)
            if len(fields) == 3 and fields[-1].startswith(('المخزون:', 'Stock:')):
                name = ' · '.join([name, *fields[1:]])
        elif key.startswith('prod:') and ' | ' in old:
            prefix = '\u2066\u2068' if old.startswith('\u2066\u2068') else ''
            name = prefix + name + ('\u2069\u200e' if prefix else '') + ' | ' + old.split(' | ', 1)[1]
        button['text'] = name
    # NULL restores the brand/default. An empty string explicitly suppresses it.
    if icon == '':
        button.pop('icon_custom_emoji_id', None)
        button['text'] = emoji.clean_label(button['text']) or {
            'nav_next': 'التالي', 'nav_prev': 'السابق'
        }.get(key, button['text'])
    elif icon:
        if icon.isascii() and icon.isdigit():
            button['icon_custom_emoji_id'] = icon
        else:
            button.pop('icon_custom_emoji_id', None)
            button['text'] = icon + ' ' + button['text']
    return button


def listing_caption(name, price, quantity):
    """Reserve room for both fields on a single Telegram button."""
    name = ' '.join(name.replace('|', '·').split())
    suffix = f' | {price} | 📦 {quantity}'
    limit = max(12, 40 - len(suffix))
    if len(name) > limit:
        name = re.sub(r'\s+[·-]\s+', ' ', name)
        name = re.sub(r'(\d+)\s*(?:أيام|days?)\b', r'\1D', name, flags=re.I)
        name = re.sub(r'(\d+)\s*(?:أشهر|months?)\b', r'\1M', name, flags=re.I)
        name = re.sub(r'\bيومان\b', '2D', name)
    if len(name) > limit:
        name = re.sub(r'(\d+[KMB])\s+tokens?\b', r'\1', name, flags=re.I)
        name = re.sub(r'\bno warranty\b', 'NW', name, flags=re.I)
    if limit < len(name) <= limit + 4:
        name = re.sub(r'^ChatGPT ', 'GPT ', name, flags=re.I)
    if len(name) > limit:
        # Shorten at word boundaries so plan sizes aren't cut in half.
        words = name.split()
        tail = []
        while len(words) > 1 and len(' '.join([words[-1], *tail])) <= limit // 3:
            tail.insert(0, words.pop())
        end = ' '.join(tail)
        while len(words) > 1 and len(' '.join(words)) + len(end) + 1 > limit:
            words.pop()
        name = ' '.join(words)[:limit-len(end)-1] + '…' + end
    # Isolate the name so Arabic text cannot reverse the price and stock.
    return '\u2066\u2068' + name + '\u2069' + suffix + '\u2069'


def render_product(s, cid, button, key):
    """Format the public catalogue only, leaving checkout and wallet currency alone."""
    import merchant_catalog as mc
    import owner_stock
    kind, pid = key.split(':', 1)
    if kind == 'mini':
        pid = mc.preview_description_id(int(pid))
        quantity = owner_stock.public(s, pid)
    else:
        quantity = mc.stock(pid)
        # An imported title containing "|" may have been formatted by the
        # legacy currency switcher. Recover the name before applying edits.
        if button['text'].startswith('\u2066\u2068'):
            button['text'] = emoji.clean_label(s.name(pid, cid).replace('|', '·'))
    value = s.amount(pid, 'USD')
    price = f'${value:.2f}' if value is not None else '—'
    apply_edit(button, key)
    button['style'] = 'success' if quantity > 0 else 'danger'
    button['text'] = listing_caption(button['text'], price, quantity)


def render(s, cid, markup, defaults):
    """Apply edits after Telegram's default emoji cleanup, including on photos."""
    decorated = emoji.decorate(markup, defaults)
    if 'inline_keyboard' not in decorated:
        if 'keyboard' in decorated:
            rows = []
            for row in decorated['keyboard']:
                buttons = []
                for button in row:
                    label = button['text']
                    if s.G['MENU'].get(label) == 'admin':
                        continue
                    # Telegram posts the caption, so route edited text to its
                    # original menu command even after the process restarts.
                    buttons.append(apply_edit(button, 'reply:' + label))
                if buttons:
                    rows.append(buttons)
            decorated['keyboard'] = rows
        return decorated
    owner = bool(cid and cid == s.G.get('ADMIN_ID'))
    # The merchant catalogue includes its page control even for a single page.
    # Other keyboards also use item: callbacks for previews and Buy Now buttons.
    catalogue = any(b.get('_edit_key') == 'nav_page'
                    for row in markup['inline_keyboard'] for b in row)
    for before, after in zip(markup['inline_keyboard'], decorated['inline_keyboard']):
        for original, button in zip(before, after):
            button.pop('_edit_key', None)
            preview = button.pop('_preview_key', None)
            if preview:
                apply_edit(button, preview)
                continue
            if button.get('callback_data') == 'admin':
                button.update(text='الرئيسية', callback_data='home')
                continue
            key = identify(original)
            if not key:
                continue
            if catalogue and key.startswith(('prod:', 'mini:')):
                render_product(s, cid, button, key)
                continue
            if key in ('nav_page', 'nav_prev', 'nav_next'):
                button.pop('icon_custom_emoji_id', None)
            if owner and key.startswith('other:'):
                with _lock:
                    recent = _recent.setdefault(cid, OrderedDict())
                    recent[key] = button['text'][:80]
                    recent.move_to_end(key)
                    if len(recent) > 160:
                        recent.popitem(last=False)
            apply_edit(button, key)
    return decorated


def original_reply(text):
    for key in _overrides:
        if key.startswith('reply:'):
            label = key[6:]
            if apply_edit({'text': label}, key)['text'] == text:
                return label
    return text


def items(s, cid, group):
    if group == 'w':
        import wallet_deposits
        return list(wallet_deposits.ICON_LABELS.items())
    if group == 'h':
        import welcome_editor
        return [(b['_edit_key'], b['text']) for row in welcome_editor.home_rows(cid) + controls(s, cid) for b in row]
    if group == 'k':
        labels = dict.fromkeys(emoji.clean_label(b['text']) for row in s.menu(cid)['keyboard'] for b in row)
        return [('reply:' + label, label) for label in labels if s.G['MENU'].get(label) != 'admin']
    if group == 'r':
        with _lock:
            return list(reversed(list(_recent.get(cid, {}).items())))
    if group == 'v':
        import button_layout
        return [(key, s.ui_label(key, entry[0])) for key, entry in button_layout.NAV_BUTTONS.items()] + [('nav_page', 'رقم الصفحة')]
    import merchant_catalog as mc
    if group == 'f':
        keys = list(dict.fromkeys([*mc.MINI_SECTION_ORDER, *mc.AI_SECTIONS]))
        return [('section:' + k, s.ui_label('section:' + k,
                 mc.AI_SECTIONS[k][0] if k in mc.AI_SECTIONS else mc.MINI_SECTION_NAMES.get(k, k)))
                for k in keys]
    products = [('prod:' + pid, s.name(pid, cid)) for pid in mc.all_visible_product_ids()]
    return products + [(f'mini:{i}', s.ui_label(f'mini:{i}', entry[0]))
                       for i, entry in enumerate(mc.MINI_PRODUCTS)]


def clear(s, cid):
    with s.db() as db:
        db.execute('DELETE FROM admin_state WHERE cid=? AND action=?', (cid, STATE))


def picker(s, api, cid, mode, group, page):
    choices = items(s, cid, group)
    pages = max(1, (len(choices) + PAGE - 1) // PAGE)
    page = min(page, pages - 1)
    route = f'ob:{mode}:{group}:'
    tabs = [s.btn(title, f'ob:{mode}:{k}:0', style='primary' if k == group else None)
            for k, title in GROUPS.items()]
    rows = [[s.btn('📝 تعديل الأوصاف بالجملة', 'ob:desc', style='success')]]
    rows.extend(tabs[i:i+3] for i in range(0, len(tabs), 3))
    buttons = []
    for key, label in choices[page * PAGE:(page + 1) * PAGE]:
        button = s.btn(label[:64], route + str(page) + ':' + token(key))
        button['_preview_key'] = key
        buttons.append(button)
    width = 1 if group in ('p', 'r', 'w') else 2
    rows.extend(buttons[i:i+width] for i in range(0, len(buttons), width))
    nav = []
    if page:
        nav.append(s.btn('السابق', route + str(page - 1)))
    if page + 1 < pages:
        nav.append(s.btn('التالي', route + str(page + 1)))
    if nav:
        rows.append(nav)
    rows.append([s.btn('العودة للبوت', 'ob:exit', style='danger')])
    text = f'<b>{TITLES[mode]}</b>\n{GROUPS[group]} · {page+1}/{pages}\nاختر الزر المطلوب.'
    if group == 'r':
        text += '\nإذا ما لقيت الزر، افتح صفحته في البوت ثم ارجع هنا من /start.'
    elif group == 'w':
        text = f'<b>{TITLES[mode]}</b>\nأزرار الدفع\nاختر زرًا لتعديل أيقونته لكل مبالغ الشحن.'
    return s.send(api, cid, text, s.kb(rows))


def _draft(s, cid):
    with s.db() as db:
        row = db.execute('SELECT value FROM admin_state WHERE cid=? AND action=?', (cid, STATE)).fetchone()
    data = json.loads(row[0]) if row else None
    if isinstance(data, dict) and time.time() - data['started'] < 1800:
        return data


def _stage(s, cid, draft):
    draft.update(started=time.time(), nonce=secrets.token_hex(6))
    with s.db() as db:
        db.execute('INSERT OR REPLACE INTO admin_state VALUES (?,?,?)', (cid, STATE, json.dumps(draft)))


def _description_key(s, pid):
    import merchant_catalog as mc
    if isinstance(pid, int):
        return mc.preview_description_id(pid)
    return s.LEGACY.get(pid, pid)


def _folder_label(s, key):
    import merchant_catalog as mc
    if key == 'all':
        return 'كل المنتجات'
    default = mc.AI_SECTIONS[key][0] if key in mc.AI_SECTIONS else mc.MINI_SECTION_NAMES[key]
    return display_name('section:' + key, s.ui_label('section:' + key, default))


def _description_targets(s, lang, ids):
    import merchant_catalog as mc
    # Read titles in one snapshot, without calling the translation service for every item.
    with s.db() as db:
        rows = db.execute("""SELECT a.pid, COALESCE(NULLIF(t.value,''), a.name)
            FROM admin_products a LEFT JOIN product_text t ON t.pid=a.pid
            AND t.field='name' AND t.lang=?""", (lang,))
        names = dict(rows)
        labels = dict(db.execute("SELECT key,label FROM ui_button_labels WHERE key LIKE 'mini:%'"))
    targets = []
    for pid in ids:
        if isinstance(pid, int):
            label = display_name(f'mini:{pid}', labels.get(f'mini:{pid}') or mc.MINI_PRODUCTS[pid][0])
        else:
            label = display_name('prod:' + pid, names.get(pid) or pid)
        targets.append([_description_key(s, pid), label])
    return targets


def _description_list(s, api, cid, draft, page):
    targets = draft['targets']
    pages = (len(targets) + 19) // 20
    page = min(page, pages - 1)
    start = page * 20
    lines = [f"<b>{s.esc(draft['title'])} · {len(targets)} منتج</b>",
             'أرسل رقم المنتج ثم | ثم وصفه. ابدأ كل منتج بسطر جديد.',
             '<code>1 | وصف المنتج الأول\n2 | وصف المنتج الثاني</code>',
             'تقدر ترسل عدة رسائل قبل الحفظ. الرقم المكرر في رسالة لاحقة يحدّث مسودته فقط.']
    changes = draft.get('changes', {})
    for i, (key, label) in enumerate(targets[start:start+20], start+1):
        lines.append(f"{i} · {s.esc(label[:65])}" + (' ✅' if key in changes else ''))
    rows = []
    nav = [s.btn(title, f"ob:desc:list:{draft['nonce']}:{n}")
           for title,n in [('السابق', page-1), ('التالي', page+1)] if 0 <= n < pages]
    if nav:
        rows.append(nav)
    if changes:
        rows.append([s.btn('معاينة التعديلات', 'ob:desc:preview:' + draft['nonce'])])
    rows.append([s.btn('إلغاء', 'ob:menu')])
    s.send(api, cid, '\n'.join(lines), s.kb(rows))


def _description_preview(s, api, cid, draft):
    labels = dict(draft['targets'])
    changes = draft['changes']
    nonce = draft['nonce']
    examples = list(changes.items())[:3]
    lines = [f"<b>معاينة · {s.esc(draft['title'])} · {len(changes)} منتج</b>",
             'سيُستبدل الوصف الحالي باللغة المختارة عند التأكيد فقط.']
    for key, text in examples:
        limit = 1500 if len(examples) == 1 else 400
        lines.append('<b>' + s.esc(labels[key][:80]) + '</b>\n' + s.esc(text[:limit]) +
                     ('…' if len(text) > limit else ''))
    if len(changes) > len(examples):
        lines.append('المعروض عينة من أول ثلاثة منتجات.')
    rows = [[s.btn(f'تأكيد حفظ {len(changes)} وصف', 'ob:desc:save:' + nonce, style='success')]]
    if draft['mode'] == 'many':
        rows.append([s.btn('عرض الأرقام وإضافة المزيد', f'ob:desc:list:{nonce}:0')])
    rows.append([s.btn('إلغاء بدون حفظ', 'ob:menu')])
    s.send(api, cid, '\n\n'.join(lines), s.kb(rows))


def description_action(s, api, cid, data):
    import merchant_catalog as mc
    cancel = [s.btn('إلغاء', 'ob:menu')]
    if data == 'ob:desc':
        clear(s, cid)
        rows = [[s.btn('العربية', 'ob:desc:ar'), s.btn('English', 'ob:desc:en')], cancel]
        return s.send(api, cid, '<b>تعديل الأوصاف بالجملة</b>\nاختر لغة الوصف. تبقى اللغة الأخرى كما هي. التعديل يخص المنتجات المعروضة في البوت.', s.kb(rows))
    if data in ('ob:desc:ar', 'ob:desc:en'):
        clear(s, cid)
        groups = mc.folder_items()
        buttons = [s.btn(_folder_label(s, key), data + ':' + key) for key in groups]
        rows = [[s.btn('كل المنتجات', data + ':all', style='primary')]]
        rows.extend(buttons[i:i+2] for i in range(0, len(buttons), 2))
        return s.send(api, cid, 'اختر الكل أو مجلدًا. تعديل المنتج ينعكس في كل المجلدات اللي يظهر فيها.', s.kb(rows + [cancel]))
    match = re.fullmatch(r'ob:desc:(ar|en):([a-z_]+)(?::(one|many))?', data)
    if match:
        lang, scope, mode = match.groups()
        groups = mc.folder_items()
        ids = mc.mixed_items(groups) if scope == 'all' else groups.get(scope, [])
        if not ids:
            return s.send(api, cid, 'لا توجد منتجات معروضة هنا.', s.kb([cancel]))
        label = _folder_label(s, scope)
        title = label + (' · عربي' if lang == 'ar' else ' · English')
        if not mode:
            clear(s, cid)
            rows = [[s.btn('وصف موحّد', data + ':one')], [s.btn('أوصاف مختلفة بالأرقام', data + ':many')], cancel]
            return s.send(api, cid, f'<b>{s.esc(title)} · {len(ids)} منتج</b>\nاختر طريقة التعديل.', s.kb(rows))
        draft = dict(targets=_description_targets(s, lang, ids), title=title, mode=mode, lang=lang, scope=scope)
        _stage(s, cid, draft)
        if mode == 'many':
            return _description_list(s, api, cid, draft, 0)
        prompt = '\nأرسل وصفًا واحدًا حتى 1500 حرف. لإدراج اسم كل منتج تلقائيًا اكتب <code>{المنتج}</code>.\nمثال\n<code>تفاصيل {المنتج}\nيرجى مراجعة المدة قبل الشراء.</code>'
        if lang == 'en':
            prompt = prompt.replace('{المنتج}', '{name}').replace('تفاصيل {name}', '{name} details').replace('يرجى مراجعة المدة قبل الشراء.', 'Check the duration before purchase.')
        return s.send(api, cid, f'<b>{s.esc(title)} · {len(ids)} منتج</b>' + prompt, s.kb([cancel]))
    match = re.fullmatch(r'ob:desc:(list|preview|save):([0-9a-f]{12})(?::([0-9]{1,5}))?', data)
    draft = _draft(s, cid)
    if not match or not draft or match[2] != draft['nonce']:
        return s.send(api, cid, 'انتهت صلاحية هذه المعاينة. استخدم آخر رسالة للتعديل.')
    if match[1] == 'list':
        return _description_list(s, api, cid, draft, int(match[3] or 0))
    if not draft.get('changes'):
        return
    if match[1] == 'preview':
        return _description_preview(s, api, cid, draft)
    groups = mc.folder_items()
    ids = mc.mixed_items(groups) if draft['scope'] == 'all' else groups.get(draft['scope'], [])
    if {_description_key(s, pid) for pid in ids} != set(dict(draft['targets'])):
        clear(s, cid)
        return s.send(api, cid, 'تغيّرت قائمة المنتجات. ابدأ من جديد حتى لا يتغير وصف منتج آخر.', s.kb([cancel]))
    lang = draft['lang']
    with s.db() as db:
        # Consume only this revision. A repeated click cannot save a stale preview.
        if not db.execute('DELETE FROM admin_state WHERE cid=? AND action=? AND value=?',
                          (cid, STATE, json.dumps(draft))).rowcount:
            return
        db.executemany("INSERT OR REPLACE INTO product_text(pid,field,lang,value) VALUES (?,'description',?,?)",
                       [(key, lang, val) for key,val in draft['changes'].items()])
        db.executemany("DELETE FROM description_emoji WHERE pid=? AND lang=?",
                       [(key, lang) for key in draft['changes']])
    return s.send(api, cid, f"✅ تم تحديث وصف {len(draft['changes'])} منتج في البوت.",
                  s.kb([[s.btn('تعديل دفعة أخرى', 'ob:desc'), s.btn('الرئيسية', 'ob:exit')]]))


def description_message(s, api, cid, draft, text):
    targets = draft['targets']
    changes = {}
    try:
        if draft['mode'] == 'one':
            entries = [(i, text) for i in range(1, len(targets)+1)]
        else:
            entries = []
            for line in text.splitlines():
                m = re.fullmatch(r'\s*(\d{1,6})\s*[|｜]\s*(.*)', line)
                if m:
                    entries.append([int(m[1]), m[2]])
                elif entries:
                    entries[-1][1] += '\n' + line
                else:
                    raise ValueError('اكتب كل رقم بهذا الشكل 1 | الوصف')
        if not entries:
            raise ValueError('أرسل الوصف برسالة نصية.')
        for i, body in entries:
            if not 1 <= i <= len(targets):
                raise ValueError(f'رقم المنتج {i} غير موجود.')
            key, label = targets[i-1]
            if key in changes:
                raise ValueError(f'تكرر رقم المنتج {i} في الرسالة.')
            value = body.strip().replace('{المنتج}', label).replace('{name}', label)
            if not 1 <= len(value) <= 1500:
                raise ValueError(f'وصف المنتج {i} لازم يكون من 1 إلى 1500 حرف.')
            if draft['lang'] == 'en' and re.search('[ء-ي]', value):
                raise ValueError(f'استخدم نصًا إنجليزيًا للمنتج {i} أو اختر العربية.')
            if draft['lang'] == 'ar' and not re.search('[ء-ي]', value):
                raise ValueError(f'أضف نصًا عربيًا للمنتج {i} أو اختر English.')
            changes[key] = value
    except ValueError as error:
        return s.send(api, cid, s.esc(str(error)) + ' لم تُضف هذه الرسالة. أعد إرسالها.', s.kb([[s.btn('إلغاء', 'ob:menu')]]))
    draft.setdefault('changes', {}).update(changes)
    _stage(s, cid, draft)
    _description_preview(s, api, cid, draft)


def action(s, api, cid, data):
    if data in ('admin', 'ownerbuttons') or data.startswith('ownerbuttons:'):
        if cid and cid == s.G.get('ADMIN_ID'):
            s.home(api, cid)
        return True
    if not data.startswith('ob:'):
        if cid and cid == s.G.get('ADMIN_ID'):
            clear(s, cid)
        return False
    if not cid or cid != s.G.get('ADMIN_ID'):
        return True
    import owner_dashboard
    owner_dashboard.clear(s,cid)
    if data == 'ob:desc' or data.startswith('ob:desc:'):
        description_action(s, api, cid, data)
        return True
    clear(s, cid)
    if data == 'ob:menu':
        picker(s, api, cid, 'e', 'h', 0)
        return True
    match = re.fullmatch(r'ob:([eindar]):([hfpvkrw]):([0-9]{1,5})(?::([a-f0-9]{20}))?', data)
    if not match:
        s.home(api, cid)
        return True
    mode, group, page, selected = match.groups()
    # Keep payment network labels intact when editing their icons.
    if group == 'w' and mode == 'n':
        mode = 'e'
    if selected:
        for key, label in items(s, cid, group):
            if token(key) != selected:
                continue
            back = f'ob:e:{group}:{page}'
            suffix = f':{group}:{page}:{selected}'
            name, icon = _overrides.get(key, (None, None))
            title = s.esc(name or label)
            if mode == 'e':
                rows = [
                    [s.btn('إضافة أو تغيير أيقونة', 'ob:i' + suffix, style='primary')],
                    [s.btn('حذف الأيقونة', 'ob:d' + suffix, style='danger')],
                    [s.btn('استعادة الأيقونة الأصلية', 'ob:r' + suffix)],
                    [s.btn('رجوع', back), s.btn('الرئيسية', 'ob:exit')],
                ]
                if group != 'w':
                    rows.insert(2, [s.btn('تعديل الاسم', 'ob:n' + suffix, style='success')])
                s.send(api, cid, f'<b>{title}</b>\nاختر التعديل المطلوب.', s.kb(rows))
                return True
            if mode == 'd':
                s.send(api, cid, f'حذف أيقونة «{title}» وإبقاء الاسم فقط؟',
                       s.kb([[s.btn('تأكيد الحذف', 'ob:a' + suffix, style='danger'),
                              s.btn('إلغاء', 'ob:e' + suffix)]]))
                return True
            if mode in ('a', 'r'):
                store_edit(s, cid, key, name, '' if mode == 'a' else None)
                result = 'تم حذف الأيقونة.' if mode == 'a' else 'تمت استعادة الأيقونة الأصلية.'
                s.send(api, cid, result, s.kb([[s.btn('تعديل زر آخر', back), s.btn('الرئيسية', 'ob:exit')]]))
                return True
            state = json.dumps([mode, key, back, time.time()])
            with s.db() as db:
                db.execute('INSERT OR REPLACE INTO admin_state VALUES (?,?,?)', (cid, STATE, state))
            prompt = ('أرسل إيموجي عادي أو مخصص من تيليجرام، أو رقم الأيقونة.'
                      if mode == 'i' else 'أرسل الاسم الجديد في سطر واحد، حتى 64 حرفًا.')
            s.send(api, cid, '<b>' + title + '</b>\n' + prompt +
                   '\nللرجوع للوضع الأصلي أرسل /reset',
                   s.kb([[s.btn('إلغاء', back)]]))
            return True
    picker(s, api, cid, mode if mode in TITLES else 'e', group, int(page))
    return True


def read_icon(api, msg, text):
    for entity in msg.get('entities') or []:
        if entity.get('type') == 'custom_emoji' and entity.get('custom_emoji_id'):
            return str(entity['custom_emoji_id'])
    if re.fullmatch('[0-9]{5,20}', text):
        stickers = api.call('getCustomEmojiStickers', custom_emoji_ids=[text]) or []
        if any(str(st.get('custom_emoji_id')) == text for st in stickers):
            return text
    if text and len(text) <= 16 and text.strip('\ufe0f\u200d') and re.fullmatch(
            r'[\U0001f000-\U0001faff\u2190-\u2bff\u00a9\u00ae\ufe0f\u200d]+', text):
        return text
    return None


def message(s, api, msg):
    cid = msg.get('chat', {}).get('id')
    if not cid or cid != s.G.get('ADMIN_ID'):
        return False
    with s.db() as db:
        row = db.execute('SELECT value FROM admin_state WHERE cid=? AND action=?', (cid, STATE)).fetchone()
    if not row:
        return False
    pending = json.loads(row[0])
    if isinstance(pending, dict):
        text = (msg.get('text') or '').strip()
        if text.startswith('/') or original_reply(text) in s.G.get('MENU', {}):
            clear(s, cid)
            if text != '/cancel':
                return False
        elif time.time() - pending['started'] < 1800:
            description_message(s, api, cid, pending, text)
            return True
        clear(s, cid)
        s.send(api, cid, 'أُغلق التعديل بدون حفظ.', s.kb([[s.btn('رجوع', 'ob:menu')]]))
        return True
    mode, key, back, started = pending
    text = (msg.get('text') or '').strip()
    if text.startswith('/') and text not in ('/reset', '/cancel'):
        clear(s, cid)
        return False
    if text == '/cancel' or time.time() - started > 600:
        clear(s, cid)
        s.send(api, cid, 'أُغلق التعديل بدون حفظ.', s.kb([[s.btn('رجوع', back)]]))
        return True
    value = None
    if text != '/reset':
        if mode == 'i':
            value = read_icon(api, msg, text)
            error = 'ما تعرفت على الأيقونة. أرسل الإيموجي نفسه أو رقمه الصحيح.'
        else:
            value = text if 1 <= len(text) <= 64 and text.isprintable() else None
            error = 'أرسل اسمًا واضحًا في سطر واحد من 1 إلى 64 حرفًا.'
        if not value:
            s.send(api, cid, error, s.kb([[s.btn('إلغاء', back)]]))
            return True
    name, icon = _overrides.get(key, (None, None))
    if mode == 'i':
        icon = value
    else:
        name = value
    if key.startswith('reply:') and value and mode == 'n':
        if value in s.G['MENU'] or original_reply(value) != value:
            s.send(api, cid, 'هذا الاسم مستخدم في لوحة المفاتيح. اختر اسمًا آخر.',
                   s.kb([[s.btn('إلغاء', back)]]))
            return True
    store_edit(s, cid, key, name, icon)
    result = 'تم استرجاع الإعداد الأصلي.' if not value else (
        'تم حفظ الأيقونة.' if mode == 'i' else 'تم حفظ الاسم.')
    s.send(api, cid, '✅ ' + result + ' يظهر التعديل عند فتح الصفحة من جديد.',
           s.kb([[s.btn('تعديل زر آخر', back), s.btn('الرئيسية', 'ob:exit')]]))
    return True
