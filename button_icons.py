"""Expose fixed Telegram actions in the existing custom-emoji editor."""
import ast
import hashlib
import sys
from pathlib import Path

import iptv_extension
from animated_button_icons import clean_label

PAGE_SIZE = 24


def factory_name(node):
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Subscript):
        return literal(node.slice)
    return None


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def button_label(node):
    if isinstance(node, ast.Call) and factory_name(node.func) == 'tr' and len(node.args) >= 3:
        return literal(node.args[1]) or literal(node.args[2])
    if isinstance(node, ast.IfExp):
        return button_label(node.body) or button_label(node.orelse)
    return literal(node)


def button_routes(sources):
    routes = {}
    for source in sources:
        tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and factory_name(node.func) == 'btn' and len(node.args) >= 2:
                label, route = button_label(node.args[0]), literal(node.args[1])
            elif isinstance(node, ast.Dict):
                fields = {literal(key): value for key, value in zip(node.keys, node.values)}
                label, route = button_label(fields.get('text')), literal(fields.get('callback_data'))
            else:
                continue
            if label and route and len(route.encode()) <= 64:
                current = routes.get(route, '')
                if not current or (has_arabic(label) and not has_arabic(current)):
                    routes[route] = label
    return routes


def has_arabic(label):
    return any('\u0600' <= char <= '\u06ff' for char in label)


def icon_key(route):
    if len(route.encode()) <= 50:
        return 'route_' + route
    return 'route_hash_' + hashlib.sha256(route.encode()).hexdigest()[:32]


def install(store, namespace):
    sources = sorted(source for source in Path(__file__).resolve().parent.glob('*.py')
                     if not source.name.startswith('test_'))
    routes = button_routes(sources)
    keys = {route: icon_key(route) for route in routes}
    labels = {keys[route]: label for route, label in routes.items()}
    original_send = store.send
    original_icons = store.admin_icons
    original_setup = store.begin_icon_setup
    original_action = namespace['action']

    # Telegram sends the new text-only labels as messages on reply-button taps.
    menu_actions = namespace['MENU']
    for label, target in tuple(menu_actions.items()):
        menu_actions.setdefault(clean_label(label), target)

    def admin_icons(api, cid, page=0):
        if cid != store.G['ADMIN_ID']:
            return original_icons(api, cid)
        with store.db() as conn:
            names = dict(conn.execute('SELECT key,label FROM ui_button_labels'))
            icons = dict(conn.execute('SELECT pid,custom_emoji_id FROM category_icons'))
            categories = dict(conn.execute('SELECT cid,name FROM admin_categories ORDER BY rowid'))
            products = dict(conn.execute('SELECT pid,name FROM admin_products ORDER BY rowid'))
        methods = {
            'pay_custom_' + str(row[0]): row[1]
            for row in store.payment_methods.methods(sys.modules[store.__name__])
        }
        devices = {key: iptv_extension.DEVICE_LABELS[device][0]
                   for device, key in iptv_extension.DEVICE_ICON_KEYS.items()}
        catalogue = (*store.G['PRODUCTS'], *categories, *store.VARIANTS, *products)
        titles = {**labels, **store.UI_ICON_LABELS, **devices, **methods}
        targets = list(dict.fromkeys((*titles, 'pm:transfer_icon', *catalogue)))
        last_page = (len(targets) - 1) // PAGE_SIZE
        page = min(max(0, page), last_page)
        rows = []
        for key in targets[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]:
            if key == 'pm:transfer_icon':
                icon = store.payment_methods.transfer_icon(store)
                rows.append([store.btn('تم التحويل', key, icon)])
            else:
                title = names.get(key) or titles.get(key) or store.name(key, cid)
                rows.append([store.btn(title, 'seticon:' + key, icons.get(key))])
        navigation = []
        if page > 0:
            navigation.append(store.btn('⬅️ السابق', f'iconroutes:{page - 1}'))
        if page < last_page:
            navigation.append(store.btn('التالي ➡️', f'iconroutes:{page + 1}'))
        if navigation:
            rows.append(navigation)
        rows.append([store.btn('خيارات الأيقونات', 'iconroutes:options'),
                     store.btn('↩️ لوحة الإدارة', 'admin')])
        return store.send(api, cid, f'➕ <b>إضافة الأيقونات</b>\n'
                          f'اختر زرًا لتغيير أيقونته. صفحة {page + 1} من {last_page + 1}.',
                          store.kb(rows))

    def action(api, cid, value):
        if not value.startswith('iconroutes:'):
            return original_action(api, cid, value)
        if cid != store.G['ADMIN_ID']:
            return original_icons(api, cid)
        page = value.split(':', 1)[1]
        if page == 'options':
            return original_icons(api, cid)
        return admin_icons(api, cid, int(page) if len(page) <= 4 and page.isdecimal() else 0)

    def begin_icon_setup(api, cid, key):
        if cid != store.G['ADMIN_ID'] or key not in labels:
            return original_setup(api, cid, key)
        with store.db() as conn:
            conn.execute('INSERT OR REPLACE INTO admin_state VALUES (?,?,?)', (cid, 'icon', key))
        title = store.esc(labels[key])
        return store.send(api, cid, f'أرسل الأيقونة المتحركة الخاصة بـ <b>{title}</b>.',
                          store.kb([[store.btn('❌ إلغاء', 'cancelicon')]]))

    def send(api, cid, text, keyboard=None, **kwargs):
        rows = (keyboard or {}).get('inline_keyboard', ())
        active_keys = {keys[button['callback_data']] for row in rows for button in row
                       if button.get('callback_data') in keys}
        if active_keys and store.G['CONFIG'].get('custom_icons_enabled'):
            placeholders = ','.join('?' for _ in active_keys)
            with store.db() as conn:
                icons = dict(conn.execute(
                    f'SELECT pid,custom_emoji_id FROM category_icons WHERE pid IN ({placeholders})',
                    tuple(active_keys)))
            if icons:
                def decorate(button):
                    icon = icons.get(keys.get(button.get('callback_data')))
                    if icon and 'icon_custom_emoji_id' not in button:
                        return dict(button, icon_custom_emoji_id=icon)
                    return button

                keyboard = dict(keyboard, inline_keyboard=[
                    [decorate(button) for button in row] for row in rows])
        return original_send(api, cid, text, keyboard, **kwargs)

    store.admin_icons = admin_icons
    store.begin_icon_setup = begin_icon_setup
    store.send = send
    namespace.update(action=action, handle_action=action)
