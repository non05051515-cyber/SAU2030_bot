"""Owner-only editing of Telegram button captions and icons, independent of routing."""
from collections import OrderedDict
from hashlib import sha256
import json
import re
import threading
import time

import animated_button_icons as emoji

TITLES = {'e': 'تعديل التحكم', 'i': 'إضافة أيقونة لأي زر', 'n': 'إضافة أو تعديل اسم زر'}
GROUPS = {'h': 'الرئيسية', 'f': 'المجلدات', 'p': 'المنتجات', 'v': 'التنقل', 'k': 'لوحة المفاتيح', 'r': 'أزرار أخرى'}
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
    return [[dict(s.btn('🎛️ تعديل التحكم', 'ob:menu', style='primary'), _edit_key='owner_controls')]]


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
    rows = [tabs[:3], tabs[3:]]
    buttons = []
    for key, label in choices[page * PAGE:(page + 1) * PAGE]:
        button = s.btn(label[:64], route + str(page) + ':' + token(key))
        button['_preview_key'] = key
        buttons.append(button)
    width = 1 if group in ('p', 'r') else 2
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
    return s.send(api, cid, text, s.kb(rows))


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
    clear(s, cid)
    if data == 'ob:menu':
        picker(s, api, cid, 'e', 'h', 0)
        return True
    match = re.fullmatch(r'ob:([eindar]):([hfpvkr]):([0-9]{1,5})(?::([a-f0-9]{20}))?', data)
    if not match:
        s.home(api, cid)
        return True
    mode, group, page, selected = match.groups()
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
                    [s.btn('تعديل الاسم', 'ob:n' + suffix, style='success')],
                    [s.btn('استعادة الأيقونة الأصلية', 'ob:r' + suffix)],
                    [s.btn('رجوع', back), s.btn('الرئيسية', 'ob:exit')],
                ]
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
    picker(s, api, cid, mode, group, int(page))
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
    mode, key, back, started = json.loads(row[0])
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
