"""Expose fixed Telegram actions in the existing custom-emoji editor."""
import ast
import hashlib
from pathlib import Path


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


def install(store):
    sources = sorted(source for source in Path(__file__).resolve().parent.glob('*.py')
                     if not source.name.startswith('test_'))
    routes = button_routes(sources)
    keys = {route: icon_key(route) for route in routes}
    original_labels = store.icon_button_labels
    original_send = store.send

    def icon_button_labels():
        labels = original_labels()
        panel_routes = {button['callback_data'] for row in store.admin_panel_buttons()
                        for button in row}
        labels.update({keys[route]: label for route, label in routes.items()
                       if route not in panel_routes})
        return labels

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

    store.icon_button_labels = icon_button_labels
    store.send = send
