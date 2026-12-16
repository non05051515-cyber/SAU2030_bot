"""Anonymised purchase/topup notices posted to @SAU2030_k by @SAU2030_bot.

Events arrive from little-chat-world (Mini App purchases/topups and bot-chat
purchases/topups synced from both bots) via POST /group-notice in runner.py.
Each event carries a stable idempotency key; a claim row in the bot database
guarantees at most one group message per event, even on retries.
"""
import html
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request

GROUP_CHAT = (os.getenv('GROUP_NOTICE_CHAT_ID') or os.getenv('REQUIRED_GROUP_ID') or '@SAU2030_k').strip()
BOT_URL = 'https://t.me/SAU2030_bot'
MINI_APP_URL = (os.getenv('GROUP_NOTICE_MINI_APP_URL') or 'https://t.me/SAU2030_bot?startapp').strip()
SITE_URL = 'https://soqid.app'
ENABLED = os.getenv('GROUP_NOTICES_ENABLED', '1').strip() not in ('0', 'false', 'False')
_lock = threading.Lock()


def buttons():
    return {'inline_keyboard': [[
        {'text': 'Buy via bot', 'url': BOT_URL, 'style': 'success'},
        {'text': 'Open Mini App', 'url': MINI_APP_URL, 'style': 'success'},
        {'text': 'Open the site', 'url': SITE_URL, 'style': 'success'},
    ]]}


def _esc(value):
    return html.escape(str(value if value is not None else ''), quote=False)


def purchase_text(product, qty, via):
    return ('🛒 <b>New Purchase!</b> 🏪\n'
            '👤 User: <b>**</b>\n'
            f'📦 Product: <b>{_esc(product)}</b>\n'
            f'🔢 QTY: <b>{int(qty or 1)}</b>\n'
            '💖 Thank you for choosing us\n'
            f'📲 Via: <b>{_esc(via)}</b>')


def _amount(value):
    return ('%.2f' % float(value or 0)).rstrip('0').rstrip('.')


def topup_text(amount, method, via):
    return ('💰 <b>Balance Top-Up!</b> 🏪\n'
            '👤 User: <b>**</b>\n'
            f'💵 Amount: <b>{_amount(amount)} SAR</b>\n'
            f'💳 Method: <b>{_esc(method)}</b>\n'
            '⚡ Processed automatically\n'
            f'📲 Via: <b>{_esc(via)}</b>')


def event_text(event):
    via = 'Mini App' if str(event.get('via') or '').lower().startswith('mini') else 'Bot chat'
    if event.get('kind') == 'topup':
        return topup_text(event.get('amount'), event.get('method') or 'Balance top-up', via)
    return purchase_text(event.get('product') or 'Product', event.get('qty'), via)


def _db_path():
    return os.getenv('GROUP_NOTICE_DB_PATH') or os.getenv('DB_PATH') or 'storefront.sqlite3'


def _claim(key):
    with _lock:
        con = sqlite3.connect(_db_path(), timeout=10)
        try:
            con.execute('CREATE TABLE IF NOT EXISTS group_notices('
                        'key TEXT PRIMARY KEY, status TEXT NOT NULL, created_at INTEGER NOT NULL)')
            try:
                con.execute('INSERT INTO group_notices(key,status,created_at) VALUES(?,?,?)',
                            (key, 'pending', int(time.time())))
                con.commit()
                return True
            except sqlite3.IntegrityError:
                return False
        finally:
            con.close()


def _mark(key, status):
    with _lock:
        con = sqlite3.connect(_db_path(), timeout=10)
        try:
            if status == 'retry':
                con.execute('DELETE FROM group_notices WHERE key=?', (key,))
            else:
                con.execute('UPDATE group_notices SET status=? WHERE key=?', (status, key))
            con.commit()
        finally:
            con.close()


class Rejected(Exception):
    """Telegram definitely did not accept the message; a retry is safe."""


def _token():
    return (os.getenv('BOT_TOKEN') or '').strip()


def _telegram(method, payload):
    token = _token()
    if not token:
        raise Rejected('BOT_TOKEN missing')
    req = urllib.request.Request(
        'https://api.telegram.org/bot' + token + '/' + method,
        data=json.dumps(payload).encode(),
        headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode() or '{}')
    except urllib.error.HTTPError as exc:
        raise Rejected('telegram http %s' % exc.code)
    if not data.get('ok'):
        raise Rejected(str(data.get('description') or 'telegram error'))
    return data.get('result')


def send_once(key, text, sender=None):
    """At most one group message per key.

    A definite Telegram rejection releases the claim so the sender's retry
    (e.g. after the bot is added to the group) can succeed. An ambiguous
    network failure keeps the claim, so a duplicate can never be posted.
    """
    if not ENABLED:
        return {'ok': False, 'skipped': 'disabled'}
    if not _claim(key):
        return {'ok': True, 'duplicate': True}
    try:
        if sender is not None:
            ok = sender(text, buttons())
        else:
            ok = _telegram('sendMessage', {'chat_id': GROUP_CHAT, 'text': text,
                                           'parse_mode': 'HTML', 'reply_markup': buttons()})
    except Rejected as exc:
        _mark(key, 'retry')
        return {'ok': False, 'error': str(exc)}
    except Exception as exc:
        _mark(key, 'unknown')
        return {'ok': False, 'error': 'unknown: %s' % type(exc).__name__}
    _mark(key, 'sent' if ok else 'retry')
    return {'ok': bool(ok)}


def handle_event(event, sender=None):
    key = str(event.get('key') or '').strip()
    if not key or event.get('kind') not in ('purchase', 'topup'):
        return {'ok': False, 'error': 'invalid event'}
    return send_once(key, event_text(event), sender=sender)


def status():
    """Bot identity + group membership, without exposing any secret."""
    me = _telegram('getMe', {})
    member = None
    try:
        member = _telegram('getChatMember', {'chat_id': GROUP_CHAT, 'user_id': me.get('id')})
    except Exception as exc:
        member = {'status': 'unknown', 'error': str(exc)}
    return {'bot': me.get('username'), 'group': GROUP_CHAT,
            'member_status': (member or {}).get('status')}
