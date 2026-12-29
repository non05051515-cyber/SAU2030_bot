"""Manual wallet deposits. Only the existing owner review can credit a balance."""
import base64
import binascii
from decimal import Decimal, ROUND_HALF_UP
from http.client import HTTPException
import json
import os
import re
import secrets
import urllib.request

import payment_methods


# Keep the same method identifiers as historical receipt and review records.
METHODS = {
    'bybitid': ('Bybit Pay', 'PAYMENT_BYBIT_PAY_ID', r'[0-9]{5,20}', None),
    'bep20': ('USDT-BEP20', 'PAYMENT_USDT_BEP20', r'0x[0-9A-Fa-f]{40}', 'BSC (BEP20)'),
    'trc20': ('USDT-TRON', 'PAYMENT_USDT_TRC20', r'T[1-9A-HJ-NP-Za-km-z]{33}', 'TRON (TRC20)'),
}

# Only stable identifiers and captions belong in the owner icon picker.
# Amounts, destinations and receipt IDs stay on the original Telegram buttons.
ICON_LABELS = {
    **{'deposit:' + key: spec[0] for key, spec in METHODS.items()},
    'deposit:copy_id': 'نسخ المعرّف',
    'deposit:copy_address': 'نسخ العنوان',
    'deposit:sent': 'تم التحويل',
    'deposit:back': 'رجوع',
    'deposit:home': 'الرئيسية في الإيداع',
}


def home(s, cid):
    return dict(s.btn(s.tr(cid, '🏠 الرئيسية', '🏠 Home'), 'home', style='danger'),
                _edit_key='deposit:home')


def qr_image(variable, destination):
    # A QR is provisioned as "<recipient>:<base64 PNG>". Never reuse one
    # after changing the destination, even when a Bybit link encodes no UID.
    recipient, _, encoded = os.getenv(variable + '_QR', '').partition(':')
    if recipient != destination or not encoded or len(encoded) > 65536:
        return None
    try:
        image = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        return None
    if image.startswith(b'\x89PNG\r\n\x1a\n'):
        return image


def ready_count():
    """Startup check for configured destinations and matching QR images, without logging either."""
    ready = 0
    for _, variable, pattern, _ in METHODS.values():
        destination = os.getenv(variable, '').strip()
        if re.fullmatch(pattern, destination) and qr_image(variable, destination):
            ready += 1
    return ready


def _photo(api, cid, image, caption, keyboard):
    """Upload directly to Telegram. Never redirect recipient data to a QR service."""
    if not image or not getattr(api, 'u', None):
        return False
    boundary = 'Deposit' + secrets.token_hex(16)
    markup = api.button_markup(keyboard, cid)
    fields = dict(chat_id=str(cid), caption=caption, parse_mode='HTML',
                  reply_markup=json.dumps(markup, ensure_ascii=False))
    body = bytearray()
    for key, value in fields.items():
        body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    body.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="deposit.png"\r\nContent-Type: image/png\r\n\r\n'.encode())
    body.extend(image)
    body.extend(f'\r\n--{boundary}--\r\n'.encode())
    request = urllib.request.Request(api.u + 'sendPhoto', bytes(body),
                                     {'Content-Type': 'multipart/form-data; boundary=' + boundary})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return bool(json.load(response).get('ok'))
    except (OSError, HTTPException, ValueError):
        return False


def start(s, api, cid, method, sar):
    label, variable, pattern, network = METHODS[method]
    destination = os.getenv(variable, '').strip()
    back = dict(s.btn(s.tr(cid, 'رجوع', 'Back'), f'topup:{sar}', style='primary'),
                _edit_key='deposit:back')
    usdt = (sar / s.RATE).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    if not re.fullmatch(pattern, destination) or usdt <= 0:
        return s.send(api, cid, s.tr(cid, 'تعذّر عرض بيانات الإيداع. اختر طريقة أخرى أو تواصل مع الدعم.',
                      'Deposit details unavailable. Choose another method or contact support.'),
                      s.kb([[back, home(s, cid)]]))

    tid = secrets.token_hex(8)
    with s.db() as db:
        db.execute("""INSERT INTO wallet_topups(id,cid,amount_sar,method,external_id,status)
                      VALUES(?,?,?,?,NULL,'pending')""", (tid, cid, str(sar), method))
    lines = [f'💳 <b>{label}</b>', '',
             s.tr(cid, 'مبلغ التحويل', 'Amount to send') + f'  <b>{usdt:.2f} USDT</b>',
             s.tr(cid, 'يُضاف لمحفظتك بعد الاعتماد', 'Wallet credit after approval') + f'  {sar:.2f} SAR', '']
    if network:
        lines += [s.tr(cid, f'أرسل USDT عبر شبكة <b>{network}</b> فقط.',
                       f'Send USDT only via <b>{network}</b>.'),
                  s.tr(cid, 'عنوان الاستلام', 'Deposit address')]
        copy = s.tr(cid, 'نسخ العنوان', 'Copy address')
    else:
        lines += [s.tr(cid, 'معرّف المستلم في Bybit Pay', 'Bybit Pay recipient ID')]
        copy = s.tr(cid, 'نسخ المعرّف', 'Copy ID')
    lines += ['<code>' + s.esc(destination) + '</code>', '',
              s.tr(cid, 'بعد التحويل اضغط «تم التحويل»، ثم أرسل صورة الإيصال للمراجعة.',
                   'After sending, tap “Payment sent”, then send a photo of the receipt for review.')]
    text = '\n'.join(lines)
    keyboard = s.kb([
        [dict(text=copy, copy_text={'text': destination}, style='primary',
              _edit_key='deposit:copy_address' if network else 'deposit:copy_id')],
        [dict(s.btn(s.tr(cid, 'تم التحويل', 'Payment sent'), 'topupreceipt:' + tid,
                    payment_methods.transfer_icon(s), style='success'), _edit_key='deposit:sent')],
        [back, home(s, cid)],
    ])
    if not _photo(api, cid, qr_image(variable, destination), text, keyboard):
        return s.send(api, cid, text, keyboard)
