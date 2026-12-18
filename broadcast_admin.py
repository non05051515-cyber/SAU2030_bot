"""Admin-only broadcast messaging for VEXA STORE."""
import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PENDING = set()
BROADCAST_DRAFTS = {}
BROADCAST_LOCK = threading.Lock()
AUTO_AD_STATE = {}
USERS_FILE = Path(os.getenv('STORE_USERS_PATH', '/data/users.json'))
PRODUCT_BROADCAST = {}
DELIVERY_WORKER = None
DELIVERY_LOCK = threading.Lock()
LAST_BROADCAST_TICK = 0.0


def tick_product_broadcast(api):
    global LAST_BROADCAST_TICK
    now = time.monotonic()
    if now - LAST_BROADCAST_TICK < 30:
        return
    LAST_BROADCAST_TICK = now
    if DELIVERY_WORKER and DELIVERY_LOCK.acquire(blocking=False):
        threading.Thread(target=_run_product_worker, args=(api,), daemon=True).start()

def _run_product_worker(api):
    try:
        DELIVERY_WORKER(api)
    except Exception as exc:
        print('Product broadcast worker:', type(exc).__name__, flush=True)
    finally:
        DELIVERY_LOCK.release()


def _users():
    try:
        data = json.loads(USERS_FILE.read_text(encoding='utf-8'))
        return [int(x) for x in data]
    except Exception:
        return []


def advertising_db():
    import storefront as store
    conn = store.db()
    conn.execute('CREATE TABLE IF NOT EXISTS advertising_preferences (cid INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)')
    return conn


def ads_enabled(cid):
    with advertising_db() as conn:
        row = conn.execute('SELECT enabled FROM advertising_preferences WHERE cid=?', (cid,)).fetchone()
    return not row or bool(row[0])


def set_ads_enabled(cid, enabled):
    with advertising_db() as conn:
        conn.execute('INSERT OR REPLACE INTO advertising_preferences VALUES (?,?)', (cid, int(enabled)))


def install(namespace):
    admin_id = namespace['ADMIN_ID']
    old_action = namespace['action']
    old_receipt = namespace['handle_receipt']
    # Always use storefront helpers/state. The wrapped action can belong to an
    # extension module, which made admin:broadcast fall through previously.
    import storefront as store
    sg = store.__dict__

    def prepare_broadcast_tables(conn):
        conn.execute('CREATE TABLE IF NOT EXISTS broadcast_cooldown (id INTEGER PRIMARY KEY, until REAL NOT NULL)')
        conn.execute('CREATE TABLE IF NOT EXISTS product_broadcast_drafts (cid INTEGER PRIMARY KEY, token TEXT NOT NULL, pid TEXT NOT NULL, photo TEXT, awaiting_photo INTEGER NOT NULL DEFAULT 0)')
        draft_cols = {row[1] for row in conn.execute('PRAGMA table_info(product_broadcast_drafts)').fetchall()}
        if 'template' not in draft_cols:
            conn.execute('ALTER TABLE product_broadcast_drafts ADD COLUMN template TEXT')
        if 'awaiting_field' not in draft_cols:
            conn.execute('ALTER TABLE product_broadcast_drafts ADD COLUMN awaiting_field TEXT')
        conn.execute('CREATE TABLE IF NOT EXISTS product_broadcast_jobs (token TEXT PRIMARY KEY, pid TEXT NOT NULL, photo TEXT, status TEXT NOT NULL)')
        job_cols = {row[1] for row in conn.execute('PRAGMA table_info(product_broadcast_jobs)').fetchall()}
        if 'template' not in job_cols:
            conn.execute('ALTER TABLE product_broadcast_jobs ADD COLUMN template TEXT')
        conn.execute('CREATE TABLE IF NOT EXISTS product_broadcast_recipients (token TEXT NOT NULL, cid INTEGER NOT NULL, status TEXT NOT NULL DEFAULT "pending", PRIMARY KEY(token,cid))')
        conn.execute('CREATE TABLE IF NOT EXISTS user_delivery_status (cid INTEGER PRIMARY KEY, departed INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL DEFAULT "")')
        conn.execute('CREATE TABLE IF NOT EXISTS broadcast_stats (id INTEGER PRIMARY KEY CHECK(id=1), sent INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT "")')

    def queue_announcement(token, pid, payload):
        recipients = {uid for uid in _users() if uid > 0 and uid != admin_id}
        with sg['db']() as conn:
            prepare_broadcast_tables(conn)
            departed = {r[0] for r in conn.execute('SELECT cid FROM user_delivery_status WHERE departed=1')}
            recipients -= departed
            recipients = {uid for uid in recipients if ads_enabled(uid)}
            created = conn.execute('INSERT OR IGNORE INTO product_broadcast_jobs(token,pid,photo,status,template) VALUES (?,?,NULL,"queued",?)',
                                   (token, pid, json.dumps({'native_announcement': payload}, ensure_ascii=False))).rowcount
            if created:
                conn.executemany('INSERT OR IGNORE INTO product_broadcast_recipients(token,cid) VALUES (?,?)',
                                 [(token, uid) for uid in recipients])
            return conn.execute('SELECT COUNT(*) FROM product_broadcast_recipients WHERE token=?', (token,)).fetchone()[0]

    namespace['queue_product_announcement'] = queue_announcement

    def draft(cid):
        with sg['db']() as conn:
            prepare_broadcast_tables(conn)
            row = conn.execute('SELECT token,pid,photo,awaiting_photo,template,awaiting_field FROM product_broadcast_drafts WHERE cid=?', (cid,)).fetchone()
        if not row:
            return None
        result = dict(zip(('token', 'pid', 'photo', 'awaiting_photo', 'template', 'awaiting_field'), row))
        try:
            result['template'] = json.loads(result.get('template') or '{}')
        except Exception:
            result['template'] = {}
        return result

    def save_draft(cid, pending):
        with sg['db']() as conn:
            prepare_broadcast_tables(conn)
            conn.execute('INSERT OR REPLACE INTO product_broadcast_drafts(cid,token,pid,photo,awaiting_photo,template,awaiting_field) VALUES (?,?,?,?,?,?,?)',
                         (cid, pending['token'], pending['pid'], pending.get('photo'), int(bool(pending.get('awaiting_photo'))),
                          json.dumps(pending.get('template') or {}, ensure_ascii=False), pending.get('awaiting_field')))

    def clear_draft(cid):
        with sg['db']() as conn:
            prepare_broadcast_tables(conn)
            conn.execute('DELETE FROM product_broadcast_drafts WHERE cid=?', (cid,))

    def admin_panel(api, cid):
        if cid != admin_id:
            return namespace['show_home'](api, cid)
        PENDING.discard(cid)
        BROADCAST_DRAFTS.pop(cid, None)
        AUTO_AD_STATE.pop(cid, None)
        PRODUCT_BROADCAST.pop(cid, None)
        clear_draft(cid)
        with sg['db']() as conn:
            conn.execute("DELETE FROM admin_state WHERE cid=? AND action IN ('price','product_text','product_photo','coupon_name','coupon_amount','payment_method','category_description','wallet_credit_admin')", (cid,))
            orders_count = conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0]
            review_count = conn.execute('SELECT COUNT(*) FROM orders WHERE status="review"').fetchone()[0]
            activity_count = sg['total_activity_count'](conn)
        text = (f'🧾 <b>لوحة إدارة VEXA</b>\n\n'
                f'الطلبات: <b>{orders_count}</b>\n'
                f'بانتظار المراجعة: <b>{review_count}</b>\n'
                f'سجل الاختيارات: <b>{activity_count}</b>')
        sg['send'](api, cid, text, sg['kb']([
            [sg['btn']('🔔 الطلبات الجديدة / التسليم', 'admin:orders', style='primary')],
            [sg['btn']('👥 مستخدمو البوت', 'admin:users', style='success')],
            [sg['btn']('➕ إضافة رصيد لمحفظة عميل', 'admin:wallet_credit', style='success')],
            [sg['btn']('👀 نشاط العملاء', 'admin:activity')],
            [sg['btn']('👁 عرض/إخفاء المنتجات', 'admin:visibility', style='primary')],
            [sg['btn']('🖼️ صورة المنتج', 'admin:photos')],
            [sg['btn']('✏️ تعديل اسم المنتج', 'admin:editname')],
            [sg['btn']('➕ إضافة / تعديل وصف المنتج', 'admin:editdesc', style='primary')],
            [sg['btn']('➕ إضافة منتج', 'admin:addproduct', style='success'), sg['btn']('📦 منتجاتي', 'admin:myproducts', style='primary')],
            [sg['btn']('➕ إضافة منتج داخل قسم', 'admin:addtocategory', style='success')],
            [sg['btn']('📦 تعديل توفر المنتج', 'admin:stock', style='primary')],
            [sg['btn']('إضافة بيانات تسليم المنتجات', 'localstockmenu', style='success')],
            [sg['btn']('🏦 طرق الدفع / إضافة طريقة دفع', 'pm:list', style='success')],
            [sg['btn']('🎟 أكواد الخصم', 'couponadmin:list', style='primary')],
            [sg['btn']('إعداد صفحة أكواد ChatGPT', 'codeui:panel')],
            [sg['btn']('🔗 ربط منتج بـPandora', 'admin:pandoralink', style='success')],
            [sg['btn']('✏️ تعديل سعر منتج', 'admin:prices', style='primary')],
            [sg['btn']('🎛 إعداد عرض بيانات المنتج', 'admin:info', style='primary')],
            [sg['btn']('✉️ إرسال رسالة خاصة', 'private_send:start', style='primary')],
            [sg['btn']('📢 إرسال رسالة للجميع', 'admin:broadcast', style='primary')],
            [sg['btn']('🛍 إرسال منتج للجميع', 'admin:product_broadcast', style='primary')],
            [sg['btn']('📢 إعلان منتج', 'ad:home', style='success')],
            [sg['btn']('↕️ ترتيب ظهور المنتجات', 'admin:product_order', style='primary')],
            [sg['btn']('📢 إعداد قناة إعلانات المنتجات', 'merchant:channel', style='success')],
            [sg['btn']('📊 الإحصائيات', 'admin:stats')],
            [sg['btn']('➕ إضافة أيقونة', 'admin:icons', style='success')],
            [sg['btn']('⚙️ إدارة أزرار المتجر', 'admin:buttonlabels')],
            [sg['btn'](sg['ui_label']('ui_category_description', 'تعديل وصف القسم'), 'admin:categorydesc', sg['ui_icon']('ui_category_description'))],
            [sg['btn']('🖼️ إضافة صورة / تعديل رسالة الترحيب', 'admin:welcome', sg['ui_icon']('ui_welcome'))],
            [sg['btn']('🏠 الرئيسية', 'home')],
        ]))

    def categories(api, cid):
        with sg['db']() as conn:
            custom = conn.execute('SELECT cid,name FROM admin_categories ORDER BY rowid').fetchall()
        entries = [(pid, product['name']) for pid, product in sg['G']['PRODUCTS'].items()] + custom
        rows = [[sg['btn'](title, 'pbcat:' + pid)] for pid, title in entries if sg['category_visible'](pid)]
        return sg['send'](api, cid, '🛍 <b>إرسال منتج للجميع</b>\n\nاختر القسم:', sg['kb'](rows + [[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))

    def products_in_category(category):
        if category not in sg['G']['PRODUCTS'] and not sg['custom_category'](category):
            return []
        return sg['admin_category_product_ids'](category)

    def default_template():
        return {
            'custom_text': '',
            'button_text': '🛒 شراء الآن',
        }

    def merged_template(value=None):
        result = default_template()
        if isinstance(value, dict):
            if 'custom_text' in value and value.get('custom_text') is not None:
                result['custom_text'] = str(value.get('custom_text') or '')[:3500]
            if value.get('button_text'):
                result['button_text'] = str(value['button_text'])[:40]
        return result

    def product_card(api, cid, pid, photo=None, template=None):
        """Send the admin-authored ad text, with a direct button to the selected product."""
        if isinstance(template, dict) and isinstance(template.get('native_announcement'), dict):
            payload = template['native_announcement']
            if 'localized' in payload:
                payload = payload['localized'].get(sg['prefs'](cid)[0], payload['localized']['ar'])
            if payload.get('photo'):
                return api.call('sendPhoto', chat_id=cid, photo=payload['photo'],
                                caption=payload.get('text', '')[:1024],
                                caption_entities=payload.get('entities', []),
                                reply_markup=payload['reply_markup'])
            return api.call('sendMessage', chat_id=cid, text=payload['text'],
                            entities=payload.get('entities', []), reply_markup=payload['reply_markup'])
        tpl = merged_template(template)
        body = (tpl.get('custom_text') or '').strip()
        if not body:
            cp = sg['custom_product'](pid)
            qty = cp[6] if cp else None
            body = '🛍 <b>' + sg['esc'](sg['name'](pid, cid)) + '</b>'
            if qty is not None:
                body += '\n📦 <b>الكمية:</b> ' + str(qty)
            body += '\n💵 <b>السعر:</b> ' + sg['esc'](sg['price'](cid, pid))
        button = sg['btn'](tpl.get('button_text') or '🛒 شراء الآن', 'item:' + pid,
                           sg['ui_icon']('ui_broadcast_buy'), style='success')
        markup = sg['kb']([[button]])
        if photo:
            result = api.call('sendPhoto', chat_id=cid, photo=photo, caption=body[:1000],
                              parse_mode='HTML', reply_markup=markup)
            if result:
                return result
        return sg['send'](api, cid, body[:3900], markup)

    def product_preview(api, cid, pending):
        template = merged_template(pending.get('template'))
        product_card(api, cid, pending['pid'], pending.get('photo'), template=template)
        token = pending['token']
        return sg['send'](
            api, cid,
            'جهّز الإعلان من خيارين فقط:',
            sg['kb']([
                [sg['btn']('📝 كتابة / تعديل نص الإعلان', 'pbtext:' + token, style='primary')],
                [sg['btn']('🖼️ إضافة / تغيير صورة', 'pbphoto:' + token)],
                [sg['btn']('✅ إرسال للجميع', 'pbconfirm:' + token, style='success')],
                [sg['btn']('❌ إلغاء', 'admin:product_broadcast')]
            ])
        )

    def deliver_queued(api):
        with sg['db']() as conn:
            prepare_broadcast_tables(conn)
            cooldown = conn.execute('SELECT until FROM broadcast_cooldown WHERE id=1').fetchone()
            if cooldown and cooldown[0] > time.time():
                return
            # Emergency stop for the stuck product broadcast requested by the admin.
            # Mark this specific persisted job cancelled so a Railway restart will
            # not resume it and keep sending progress/completion notifications.
            conn.execute('UPDATE product_broadcast_jobs SET status="cancelled" WHERE token=? AND status IN ("queued","running")', ('0ef24b184fc7',))
            jobs = conn.execute('SELECT token,pid,photo,template FROM product_broadcast_jobs WHERE status IN ("queued","running") ORDER BY rowid').fetchall()
        for token, pid, photo, template_json in jobs:
            try:
                job_template = json.loads(template_json or '{}')
            except Exception:
                job_template = {}
            with sg['db']() as conn:
                conn.execute('UPDATE product_broadcast_jobs SET status="running" WHERE token=?', (token,))
                recipients = [row[0] for row in conn.execute('SELECT cid FROM product_broadcast_recipients WHERE token=? AND status="pending" ORDER BY cid LIMIT 100', (token,))]
                total = conn.execute('SELECT COUNT(*) FROM product_broadcast_recipients WHERE token=?', (token,)).fetchone()[0]
            print('Product broadcast started:', token, 'remaining:', len(recipients), flush=True)

            def deliver_product(user_id):
                try:
                    result = product_card(api, user_id, pid, photo, job_template)
                except Exception as exc:
                    print('Product delivery error:', type(exc).__name__, str(exc)[:200], flush=True)
                    result = None
                error = getattr(api, 'last_error', None)
                if not result and error and error.get('code') == 429:
                    try:
                        retry_after = max(1, int(error.get('retry_after') or 60))
                    except (TypeError, ValueError):
                        retry_after = 60
                    with sg['db']() as conn:
                        conn.execute('INSERT OR REPLACE INTO broadcast_cooldown VALUES (1,?)', (time.time() + retry_after + 1,))
                    return 'paused'
                departed = int(not result and error and error.get('code') == 403 and
                               ('blocked by the user' in error.get('description', '') or
                                'user is deactivated' in error.get('description', '')))
                with sg['db']() as conn:
                    conn.execute('UPDATE product_broadcast_recipients SET status=? WHERE token=? AND cid=?',
                                 ('sent' if result else 'failed', token, user_id))
                    conn.execute('INSERT INTO user_delivery_status(cid,departed,updated_at) VALUES (?,?,?) ON CONFLICT(cid) DO UPDATE SET departed=excluded.departed, updated_at=excluded.updated_at',
                                 (user_id, departed, sg['now_saudi']()))
                return bool(result)

            # One request at a time, at most ten per second, in batches of 100.
            # A flood response pauses the whole queue and leaves this user pending.
            for user_id in recipients:
                if not ads_enabled(user_id):
                    with sg['db']() as conn:
                        conn.execute('UPDATE product_broadcast_recipients SET status="skipped" WHERE token=? AND cid=?', (token, user_id))
                    continue
                with sg['db']() as conn:
                    departed = conn.execute('SELECT departed FROM user_delivery_status WHERE cid=?', (user_id,)).fetchone()
                    if user_id <= 0 or (departed and departed[0]):
                        conn.execute('UPDATE product_broadcast_recipients SET status="failed" WHERE token=? AND cid=?', (token, user_id))
                        continue
                time.sleep(0.1)
                if deliver_product(user_id) == 'paused':
                    return
            with sg['db']() as conn:
                pending = conn.execute('SELECT 1 FROM product_broadcast_recipients WHERE token=? AND status="pending" LIMIT 1', (token,)).fetchone()
            if pending:
                return
            with sg['db']() as conn:
                ok = conn.execute('SELECT COUNT(*) FROM product_broadcast_recipients WHERE token=? AND status="sent"', (token,)).fetchone()[0]
                failed = conn.execute('SELECT COUNT(*) FROM product_broadcast_recipients WHERE token=? AND status="failed"', (token,)).fetchone()[0]
                conn.execute('UPDATE product_broadcast_jobs SET status="done" WHERE token=?', (token,))
                conn.execute('INSERT OR REPLACE INTO broadcast_stats(id,sent,failed,created_at) VALUES (1,?,?,?)', (ok, failed, sg['now_saudi']()))
            print('Product broadcast completed:', token, 'sent:', ok, 'failed:', failed, flush=True)
            try:
                sg['send'](api, admin_id, f'✅ اكتمل إرسال المنتج.\\nوصل إلى: <b>{ok}</b>\\nتعذر الإرسال إلى: <b>{failed}</b>', sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
            except Exception as exc:
                print('Product broadcast completion notification:', type(exc).__name__, flush=True)

    global DELIVERY_WORKER
    DELIVERY_WORKER = deliver_queued

    def wallet_credit_prompt(api, cid):
        with sg['db']() as conn:
            conn.execute('INSERT OR REPLACE INTO admin_state(cid,action,value) VALUES (?,?,?)',
                         (cid, 'wallet_credit_admin', json.dumps({'step': 'customer'})))
        return sg['send'](api, cid,
                          '➕ <b>إضافة رصيد لمحفظة عميل</b>\n\nأرسل رقم حساب العميل (Chat ID).',
                          sg['kb']([[sg['btn']('❌ إلغاء', 'admin:wallet_credit_cancel')]]))

    def handle_wallet_credit_message(api, message):
        cid = message.get('chat', {}).get('id')
        if cid != admin_id:
            return False
        with sg['db']() as conn:
            row = conn.execute("SELECT value FROM admin_state WHERE cid=? AND action='wallet_credit_admin'", (cid,)).fetchone()
        if not row:
            return False
        try:
            state = json.loads(row[0])
        except (TypeError, ValueError):
            state = {}
        raw = (message.get('text') or '').strip()
        if state.get('step') == 'customer':
            if not raw.isdecimal() or int(raw) <= 0:
                sg['send'](api, cid, '⚠️ أرسل رقم Chat ID صحيحًا بالأرقام فقط.')
                return True
            state.update(step='amount', customer=int(raw))
            with sg['db']() as conn:
                conn.execute("UPDATE admin_state SET value=? WHERE cid=? AND action='wallet_credit_admin'",
                             (json.dumps(state), cid))
            sg['send'](api, cid, f'👤 رقم العميل: <code>{state["customer"]}</code>\n\nأرسل مبلغ الإضافة بالريال السعودي. مثال: <code>25</code> أو <code>12.50</code>.')
            return True
        if state.get('step') == 'amount':
            try:
                value = sg['Decimal'](raw.replace(',', '.'))
                if not value.is_finite() or value <= 0 or value > sg['Decimal']('100000') or value.as_tuple().exponent < -2:
                    raise ValueError
                value = value.quantize(sg['Decimal']('0.01'))
            except Exception:
                sg['send'](api, cid, '⚠️ أرسل مبلغًا موجبًا صحيحًا، بحد أقصى منزلتين عشريتين وبحد أقصى 100,000 ريال.')
                return True
            state.update(step='confirm', amount=str(value))
            current = sg['wallet_balance'](state['customer'])
            updated = (current + value).quantize(sg['Decimal']('0.01'))
            with sg['db']() as conn:
                conn.execute("UPDATE admin_state SET value=? WHERE cid=? AND action='wallet_credit_admin'",
                             (json.dumps(state), cid))
            return sg['send'](api, cid,
                f'تأكيد إضافة الرصيد؟\n\n👤 العميل: <code>{state["customer"]}</code>\n➕ المبلغ: <b>{value:.2f} ريال</b>\n💳 الرصيد الحالي: <b>{current:.2f} ريال</b>\n💰 الرصيد بعد الإضافة: <b>{updated:.2f} ريال</b>',
                sg['kb']([[sg['btn']('✅ تأكيد الإضافة', 'admin:wallet_credit_confirm', style='success')],
                          [sg['btn']('❌ إلغاء', 'admin:wallet_credit_cancel', style='danger')]]))
        return True

    def complete_wallet_credit(api, cid):
        if sg.get('sync_enabled', lambda: False)():
            with sg['db']() as conn:
                conn.execute('BEGIN IMMEDIATE')
                row = conn.execute(
                    "SELECT value FROM admin_state WHERE cid=? AND action='wallet_credit_admin'",
                    (cid,),
                ).fetchone()
                if not row:
                    return sg['send'](api, cid, 'ℹ️ لا توجد إضافة رصيد بانتظار التأكيد.',
                                      sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
                try:
                    state = json.loads(row[0])
                    customer = int(state['customer'])
                    amount = sg['Decimal'](state['amount']).quantize(sg['Decimal']('0.01'))
                except Exception:
                    conn.execute(
                        "DELETE FROM admin_state WHERE cid=? AND action='wallet_credit_admin'",
                        (cid,),
                    )
                    return sg['send'](api, cid, '⚠️ انتهت صلاحية بيانات العملية. ابدأ الإضافة من جديد.',
                                      sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
                if state.get('step') != 'confirm' or customer <= 0 or amount <= 0:
                    return sg['send'](api, cid, '⚠️ العملية غير مكتملة. ابدأ الإضافة من جديد.',
                                      sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
                operation_id = state.get('sync_operation_id') or uuid.uuid4().hex
                state['sync_operation_id'] = operation_id
                conn.execute(
                    "UPDATE admin_state SET value=? WHERE cid=? AND action='wallet_credit_admin'",
                    (json.dumps(state), cid),
                )
            delta_usd = (amount / sg['RATE']).quantize(
                sg['Decimal']('0.01'), rounding=sg['ROUND_HALF_UP'])
            try:
                result = sg['sync_apply_wallet'](
                    customer, delta_usd, 'admin_adjustment',
                    'admin_adjustment:sau2030_bot:' + operation_id, operation_id)
            except Exception as exc:
                print('SOQID sync admin adjustment failed: ' + type(exc).__name__, flush=True)
                return sg['send'](api, cid, 'تعذر مزامنة الإضافة المركزية؛ أعد المحاولة.')
            updated = sg['Decimal'](result['balance_local'])
            with sg['db']() as conn:
                conn.execute('BEGIN IMMEDIATE')
                row = conn.execute(
                    "SELECT value FROM admin_state WHERE cid=? AND action='wallet_credit_admin'",
                    (cid,),
                ).fetchone()
                if not row:
                    return
                try:
                    state = json.loads(row[0])
                except Exception:
                    return
                if state.get('sync_operation_id') != operation_id:
                    return
                conn.execute('CREATE TABLE IF NOT EXISTS admin_wallet_adjustments (id TEXT PRIMARY KEY, admin_cid INTEGER NOT NULL, customer_cid INTEGER NOT NULL, amount_sar TEXT NOT NULL, balance_before TEXT NOT NULL, balance_after TEXT NOT NULL, created_at TEXT NOT NULL)')
                conn.execute('INSERT OR IGNORE INTO wallets(cid,balance_sar) VALUES (?,?)',
                             (customer, '0'))
                conn.execute('UPDATE wallets SET balance_sar=? WHERE cid=?',
                             (str(updated), customer))
                conn.execute('INSERT OR IGNORE INTO admin_wallet_adjustments VALUES (?,?,?,?,?,?,?)',
                             (operation_id, cid, customer, str(amount),
                              str(updated - amount), str(updated), sg['now_saudi']()))
                conn.execute(
                    "DELETE FROM admin_state WHERE cid=? AND action='wallet_credit_admin'",
                    (cid,),
                )
            notified = True
            try:
                notified = bool(sg['send'](api, customer,
                    f'💳 تمت إضافة <b>{amount:.2f} ريال</b> إلى محفظتك في VEXA STORE.\n'
                    f'رصيدك الحالي: <b>{updated:.2f} ريال</b>'))
            except Exception:
                notified = False
            note = '' if notified else '\n\nتعذر إرسال إشعار للعميل، لكن تمت إضافة الرصيد بنجاح.'
            return sg['send'](api, cid,
                f'✅ تمت إضافة <b>{amount:.2f} ريال</b> إلى محفظة العميل <code>{customer}</code>.\n'
                f'رصيده الجديد: <b>{updated:.2f} ريال</b>{note}',
                sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
        with sg['db']() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute("SELECT value FROM admin_state WHERE cid=? AND action='wallet_credit_admin'", (cid,)).fetchone()
            if not row:
                return sg['send'](api, cid, 'ℹ️ لا توجد إضافة رصيد بانتظار التأكيد.', sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
            try:
                state = json.loads(row[0])
                customer = int(state['customer'])
                amount = sg['Decimal'](state['amount']).quantize(sg['Decimal']('0.01'))
            except Exception:
                conn.execute("DELETE FROM admin_state WHERE cid=? AND action='wallet_credit_admin'", (cid,))
                return sg['send'](api, cid, '⚠️ انتهت صلاحية بيانات العملية. ابدأ الإضافة من جديد.', sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
            if state.get('step') != 'confirm' or customer <= 0 or amount <= 0:
                return sg['send'](api, cid, '⚠️ العملية غير مكتملة. ابدأ الإضافة من جديد.', sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
            conn.execute('CREATE TABLE IF NOT EXISTS admin_wallet_adjustments (id TEXT PRIMARY KEY, admin_cid INTEGER NOT NULL, customer_cid INTEGER NOT NULL, amount_sar TEXT NOT NULL, balance_before TEXT NOT NULL, balance_after TEXT NOT NULL, created_at TEXT NOT NULL)')
            conn.execute('INSERT OR IGNORE INTO wallets(cid,balance_sar) VALUES (?,?)', (customer, '0'))
            current = sg['Decimal'](conn.execute('SELECT balance_sar FROM wallets WHERE cid=?', (customer,)).fetchone()[0])
            updated = (current + amount).quantize(sg['Decimal']('0.01'))
            conn.execute('UPDATE wallets SET balance_sar=? WHERE cid=?', (str(updated), customer))
            conn.execute('INSERT INTO admin_wallet_adjustments VALUES (?,?,?,?,?,?,?)',
                         (uuid.uuid4().hex, cid, customer, str(amount), str(current), str(updated), sg['now_saudi']()))
            conn.execute("DELETE FROM admin_state WHERE cid=? AND action='wallet_credit_admin'", (cid,))
        notified = True
        try:
            notified = bool(sg['send'](api, customer,
                       f'💳 تمت إضافة <b>{amount:.2f} ريال</b> إلى محفظتك في VEXA STORE.\nرصيدك الحالي: <b>{updated:.2f} ريال</b>'))
        except Exception:
            notified = False
        note = '' if notified else '\n\nتعذر إرسال إشعار للعميل، لكن تمت إضافة الرصيد بنجاح.'
        return sg['send'](api, cid,
                          f'✅ تمت إضافة <b>{amount:.2f} ريال</b> إلى محفظة العميل <code>{customer}</code>.\nرصيده الجديد: <b>{updated:.2f} ريال</b>{note}',
                          sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))

    def action(api, cid, value):
        if value.startswith('admin:wallet_credit') and cid != admin_id:
            return namespace['show_home'](api, cid)
        if cid == admin_id and value == 'admin:wallet_credit':
            return wallet_credit_prompt(api, cid)
        if cid == admin_id and value == 'admin:wallet_credit_cancel':
            with sg['db']() as conn:
                conn.execute("DELETE FROM admin_state WHERE cid=? AND action='wallet_credit_admin'", (cid,))
            return admin_panel(api, cid)
        if cid == admin_id and value == 'admin:wallet_credit_confirm':
            return complete_wallet_credit(api, cid)
        if value.startswith(('admin:product_broadcast', 'pbcat:', 'pbpick:', 'pbphoto:', 'pbconfirm:', 'pbtext:', 'pbpreview:')) and cid != admin_id:
            return namespace['show_home'](api, cid)
        if cid == admin_id and value == 'admin:product_broadcast':
            PRODUCT_BROADCAST.pop(cid, None)
            clear_draft(cid)
            return categories(api, cid)
        if cid == admin_id and value.startswith('pbcat:'):
            category = value.split(':', 1)[1]
            ids = [pid for pid in products_in_category(category) if sg['product_visible'](pid)]
            rows = [[sg['btn'](sg['name'](pid, cid), 'pbpick:' + pid)] for pid in ids]
            return sg['send'](api, cid, 'اختر المنتج الذي تريد إرساله:' if rows else 'لا توجد منتجات ظاهرة في هذا القسم.', sg['kb'](rows + [[sg['btn']('↩️ الأقسام', 'admin:product_broadcast')]]))
        if cid == admin_id and value.startswith('pbpick:'):
            pid = value.split(':', 1)[1]
            valid = pid in sg['VARIANTS'] or bool(sg['custom_product'](pid)) or (pid in sg['G']['PRODUCTS'] and products_in_category(pid) == [pid])
            if not valid or not sg['product_visible'](pid):
                return categories(api, cid)
            token = uuid.uuid4().hex[:12]
            pending = {'token': token, 'pid': pid, 'template': default_template()}
            save_draft(cid, pending)
            return product_preview(api, cid, pending)
        if cid == admin_id and value.startswith('pbtext:'):
            pending = draft(cid)
            token = value.split(':', 1)[1]
            if not pending or pending['token'] != token:
                return categories(api, cid)
            pending['awaiting_field'] = 'custom_text'
            save_draft(cid, pending)
            return sg['send'](
                api, cid,
                '📝 أرسل الآن <b>نص الإعلان كاملًا</b> كما تريد ظهوره للعملاء.\n'
                'اكتب الأيقونات والسعر والكمية والكلام كله في رسالة واحدة.',
                sg['kb']([[sg['btn']('❌ إلغاء التعديل', 'pbpreview:' + token)]])
            )
        if cid == admin_id and value.startswith('pbpreview:'):
            pending = draft(cid)
            token = value.split(':', 1)[1]
            if not pending or pending['token'] != token:
                return categories(api, cid)
            pending['awaiting_field'] = None
            save_draft(cid, pending)
            return product_preview(api, cid, pending)
        if cid == admin_id and value.startswith('pbphoto:'):
            pending = draft(cid)
            if not pending or pending['token'] != value.split(':', 1)[1]:
                return categories(api, cid)
            pending['awaiting_photo'] = True
            save_draft(cid, pending)
            return sg['send'](api, cid, '🖼️ أرسل الآن صورة الإعلان. ستظهر مع نفس النص وزر الشراء.',
                              sg['kb']([[sg['btn']('❌ إلغاء', 'admin:product_broadcast')]]))
        if cid == admin_id and value.startswith('pbconfirm:'):
            token = value.split(':', 1)[1]
            pending = draft(cid)
            if not pending or pending['token'] != token:
                with sg['db']() as conn:
                    prepare_broadcast_tables(conn)
                    row = conn.execute('SELECT status FROM product_broadcast_jobs WHERE token=?', (token,)).fetchone()
                if row:
                    return sg['send'](api, cid, 'الإرسال قيد التنفيذ.' if row[0] != 'done' else 'تم إرسال هذا الإعلان مسبقًا.')
                return sg['send'](api, cid, 'انتهت صلاحية التأكيد. اختر المنتج مرة أخرى.', sg['kb']([[sg['btn']('🛍 اختيار منتج', 'admin:product_broadcast')]]))
            if pending.get('awaiting_photo'):
                return sg['send'](api, cid, 'أرسل الصورة أولًا أو ألغِ العملية واختر المنتج من جديد.')
            pid = pending['pid']
            if not sg['product_visible'](pid):
                return sg['send'](api, cid, 'المنتج مخفي الآن. لم يتم الإرسال.')
            with sg['db']() as conn:
                prepare_broadcast_tables(conn)
                conn.execute('INSERT OR IGNORE INTO product_broadcast_jobs(token,pid,photo,status,template) VALUES (?,?,?,"queued",?)',
                             (token, pid, pending.get('photo'), json.dumps(merged_template(pending.get('template')), ensure_ascii=False)))
                conn.executemany('INSERT OR IGNORE INTO product_broadcast_recipients(token,cid) VALUES (?,?)',
                                 [(token, user_id) for user_id in set(_users()) - {admin_id} if user_id > 0 and ads_enabled(user_id)])
                conn.execute('DELETE FROM product_broadcast_drafts WHERE cid=? AND token=?', (cid, token))
            result = sg['send'](api, cid, '⏳ بدأ إرسال المنتج للمستخدمين. سأرسل لك عدد من وصلتهم الرسالة عند الانتهاء.')
            tick_product_broadcast(api)
            return result
        if cid == admin_id and value == 'admin:supplierapi':
            return sg['supplier_api_menu'](api, cid)
        if cid == admin_id and value.startswith('suppliercat:'):
            return sg['supplier_api_menu'](api, cid, value.split(':', 1)[1])
        if cid == admin_id and value.startswith('supplierpick:'):
            return sg['supplier_api_editor'](api, cid, value.split(':', 1)[1])
        if cid == admin_id and value.startswith('supplierpandora:'):
            pid = value.split(':', 1)[1]
            endpoint, api_key, service_id, enabled, provider, variant_id = sg['supplier_api_row'](pid)
            endpoint = 'https://api.pandoradigital.shop/api/v1'
            provider = 'pandora'
            with sg['db']() as conn:
                conn.execute('INSERT INTO supplier_api(pid,endpoint,api_key,service_id,enabled,provider,variant_id) VALUES (?,?,?,?,?,?,?) ON CONFLICT(pid) DO UPDATE SET endpoint=excluded.endpoint,provider=excluded.provider',
                             (pid, endpoint, api_key, service_id, enabled, provider, variant_id))
            sg['send'](api, cid, '✅ تم اختيار <b>Pandora Digital</b> لهذا المنتج.\n\nأضف الآن مفتاح API ثم Product ID وVariant ID.')
            return sg['supplier_api_editor'](api, cid, pid)
        if cid == admin_id and value.startswith('supplierset:'):
            parts = value.split(':', 2)
            if len(parts) == 3:
                field, pid = parts[1], parts[2]
                if field in ('endpoint', 'key', 'service', 'variant'):
                    action_name = {'endpoint':'supplier_endpoint','key':'supplier_key','service':'supplier_service','variant':'supplier_variant'}[field]
                    with sg['db']() as conn:
                        conn.execute('INSERT OR REPLACE INTO admin_state VALUES (?,?,?)', (cid, action_name, pid))
                    prompt = {
                        'endpoint':'أرسل رابط API الكامل، مثال: <code>https://api.pandoradigital.shop/api/v1</code>',
                        'key':'أرسل مفتاح API. لن يظهر كاملًا بعد الحفظ.',
                        'service':'أرسل Product ID لدى المورد.',
                        'variant':'أرسل Variant ID لدى المورد.'
                    }[field]
                    return sg['send'](api, cid, '🔌 <b>' + sg['esc'](sg['name'](pid, cid)) + '</b>\n\n' + prompt,
                                      sg['kb']([[sg['btn']('❌ إلغاء', 'supplierpick:' + pid)]]))
        if cid == admin_id and value.startswith('suppliertest:'):
            return sg['supplier_test_connection'](api, cid, value.split(':', 1)[1])
        if cid == admin_id and value.startswith('suppliertoggle:'):
            pid = value.split(':', 1)[1]
            endpoint, api_key, service_id, enabled, provider, variant_id = sg['supplier_api_row'](pid)
            missing = []
            if not endpoint: missing.append('رابط API')
            if not api_key: missing.append('مفتاح API')
            if provider == 'pandora' and not service_id: missing.append('Product ID')
            if provider == 'pandora' and not variant_id: missing.append('Variant ID')
            if missing:
                sg['send'](api, cid, '⚠️ تم حفظ الموجود، لكن باقي قبل التفعيل: <b>' + sg['esc'](' + '.join(missing)) + '</b>.\n\nإذا هدفك فقط تجربة المفتاح الآن اضغط 🧪 اختبار الاتصال.')
                return sg['supplier_api_editor'](api, cid, pid)
            with sg['db']() as conn:
                conn.execute('INSERT INTO supplier_api(pid,endpoint,api_key,service_id,enabled,provider,variant_id) VALUES (?,?,?,?,?,?,?) ON CONFLICT(pid) DO UPDATE SET enabled=excluded.enabled',
                             (pid, endpoint, api_key, service_id, 0 if enabled else 1, provider, variant_id))
            return sg['supplier_api_editor'](api, cid, pid)
        if cid == admin_id and value.startswith('supplierdelete:'):
            pid = value.split(':', 1)[1]
            with sg['db']() as conn:
                conn.execute('DELETE FROM supplier_api WHERE pid=?', (pid,))
            sg['send'](api, cid, '✅ تم حذف ربط API لهذا المنتج.')
            return sg['supplier_api_editor'](api, cid, pid)

        if cid == admin_id and value in ('admin:visibility', 'admin:chatgptvis'):
            return sg['visibility_categories'](api, cid)
        if cid == admin_id and value.startswith('viscat:'):
            return sg['visibility_products'](api, cid, value.split(':', 1)[1])
        if cid == admin_id and value.startswith('vistoggle:'):
            return sg['toggle_visibility'](api, cid, value.split(':', 1)[1])
        if cid == admin_id and value.startswith('chatgptvis:'):
            return sg['toggle_visibility'](api, cid, value.split(':', 1)[1])

        if cid == admin_id and not value.startswith(('txtcat:', 'txtpick:', 'txtedit:', 'photocat:', 'photopick:', 'photodel:')):
            with sg['db']() as conn:
                conn.execute("DELETE FROM admin_state WHERE cid=? AND action IN ('product_text','product_photo')", (cid,))
        if cid == admin_id and (value in ('admin:prices', 'admin:stock', 'admin:info', 'admin:editname', 'admin:editdesc', 'admin:photos', 'admin:supplierapi') or value.startswith(('pricecat:', 'pricepick:', 'priceedit:', 'stockcat:', 'stockpick:', 'stockset:', 'stockqty:', 'suppliercat:', 'supplierpick:', 'supplierset:', 'suppliertoggle:', 'suppliertest:', 'supplierdelete:', 'supplierpandora:', 'txtcat:', 'txtpick:', 'txtedit:', 'photocat:', 'photopick:', 'photodel:'))):
            PENDING.discard(cid)
            AUTO_AD_STATE.pop(cid, None)
        if cid == admin_id and value.startswith('stockqty:'):
            pid = sg['LEGACY'].get(value.split(':', 1)[1], value.split(':', 1)[1])
            if pid not in sg['VARIANTS'] and pid not in sg['G']['PRODUCTS'] and not sg['custom_product'](pid):
                return sg['send'](api, cid, 'المنتج غير موجود. اختر منتجًا آخر.')
            with sg['db']() as conn:
                conn.execute('INSERT OR REPLACE INTO admin_state VALUES (?,?,?)', (cid, 'stock_quantity', pid))
            return sg['send'](api, cid, '<b>' + sg['esc'](sg['name'](pid, cid)) + '</b>\n\n📦 الكمية الحالية: <b>' + sg['esc'](sg['product_stock'](pid)) + '</b>\n\nأرسل الكمية الجديدة كرقم، مثال: <code>4</code>.',
                              sg['kb']([[sg['btn']('❌ إلغاء', 'stockpick:' + pid)]]))
        if cid == admin_id and (value == 'admin' or value.startswith(('stockpick:', 'stockset:'))):
            with sg['db']() as conn:
                conn.execute("DELETE FROM admin_state WHERE cid=? AND action='stock_quantity'", (cid,))
        if cid == admin_id and value == 'admin:activity_reset':
            return sg['send'](api, cid, '⚠️ هل تريد حذف سجل نشاط العملاء وتصفير عداده؟ لن تتأثر الطلبات أو حسابات العملاء.', sg['kb']([[sg['btn']('✅ تأكيد التصفير', 'admin:activity_reset_confirm', style='danger')], [sg['btn']('❌ إلغاء', 'admin:activity')]]))
        if cid == admin_id and value == 'admin:activity_reset_confirm':
            with sg['db']() as conn:
                conn.execute('DELETE FROM activity')
                conn.execute("DELETE FROM sqlite_sequence WHERE name='activity'")
                conn.execute('DELETE FROM activity_totals')
                conn.execute('INSERT INTO activity_totals(id,total) VALUES (1,0)')
            sg['ACTIVITY_VIEW'].clear()
            return sg['send'](api, cid, '✅ تم تصفير نشاط العملاء. سيبدأ تسجيل التفاعلات الجديدة من الصفر.', sg['kb']([[sg['btn']('👀 نشاط العملاء', 'admin:activity')], [sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
        if cid == admin_id and value == 'admin:users':
            users = sorted(set(_users()))
            with sg['db']() as conn:
                conn.execute('CREATE TABLE IF NOT EXISTS user_delivery_status (cid INTEGER PRIMARY KEY, departed INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL DEFAULT "")')
                departed_ids = {row[0] for row in conn.execute('SELECT cid FROM user_delivery_status WHERE departed=1').fetchall()}
                recent_rows = conn.execute('SELECT cid, MAX(created_at) FROM activity GROUP BY cid ORDER BY MAX(created_at) DESC LIMIT 15').fetchall()
            customers = set(users) - {admin_id}
            available = len(customers - departed_ids)
            recent = [(uid, ts) for uid, ts in recent_rows if uid != admin_id]
            lines = ['👥 <b>عملاء البوت</b>', '', f'🟢 عدد العملاء القابلين للمراسلة (آخر حالة معروفة): <b>{available}</b>']
            if recent:
                lines += ['', '🕒 <b>آخر نشاط مسجل:</b>']
                for uid, ts in recent[:10]:
                    lines.append(f'• <code>{uid}</code> — {sg["esc"](ts)}')
            lines += ['', 'ℹ️ العدد يستبعد حساب الإدارة والحسابات التي ثبت حظرها أو تعطيلها؛ لا يتيح تيليجرام فحص كل الحسابات مباشرة.']
            return sg['send'](api, cid, '\n'.join(lines), sg['kb']([[sg['btn']('🔄 تحديث', 'admin:users')], [sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
        if cid == admin_id and value == 'admin:stats':
            try:
                users = set(_users())
            except Exception:
                users = set()
            with sg['db']() as conn:
                conn.execute('CREATE TABLE IF NOT EXISTS user_delivery_status (cid INTEGER PRIMARY KEY, departed INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL DEFAULT "")')
                conn.execute('CREATE TABLE IF NOT EXISTS broadcast_stats (id INTEGER PRIMARY KEY CHECK(id=1), sent INTEGER NOT NULL DEFAULT 0, failed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT "")')
                departed = conn.execute('SELECT COUNT(*) FROM user_delivery_status WHERE departed=1').fetchone()[0]
                row = conn.execute('SELECT sent,failed,created_at FROM broadcast_stats WHERE id=1').fetchone()
            customers = users - {admin_id}
            with sg['db']() as conn:
                excluded = {row[0] for row in conn.execute('SELECT cid FROM user_delivery_status WHERE departed=1')}
            total = len(customers)
            departed = len(customers & excluded)
            available = len(customers - excluded)
            sent, failed, created = row if row else (0, 0, 'لا توجد رسالة جماعية بعد')
            text = (f'📊 <b>إحصائيات البوت</b>\n\n'
                    f'👥 إجمالي المستخدمين: <b>{total}</b>\n'
                    f'🟢 المتاحون: <b>{available}</b>\n'
                    f'🚪 غادروا البوت: <b>{departed}</b>\n\n'
                    f'📢 <b>آخر رسالة جماعية</b>\n'
                    f'✅ تم الإرسال: <b>{sent}</b>\n'
                    f'❌ فشل الإرسال: <b>{failed}</b>\n'
                    f'🕒 {sg["esc"](created)}')
            return sg['send'](api, cid, text, sg['kb']([[sg['btn']('🔄 تحديث', 'admin:stats')], [sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
        if cid == admin_id and value == 'admin:autoad':
            AUTO_AD_STATE[cid] = {'step':'target'}
            return sg['send'](api,cid,'📣 <b>الإعلان التلقائي</b>\n\nأرسل معرف القروب مثل <code>@groupname</code> أو رقم القروب <code>-100...</code>.\nيجب أن يكون البوت داخل القروب. ',sg['kb']([[sg['btn']('⏹ إيقاف','admin:autoad_stop',style='danger')],[sg['btn']('❌ إلغاء','admin:autoad_cancel')]]))
        if cid == admin_id and value == 'admin:autoad_stop':
            with sg['db']() as conn:
                conn.execute('CREATE TABLE IF NOT EXISTS auto_ads (id INTEGER PRIMARY KEY,target TEXT,source_chat INTEGER,message_id INTEGER,interval_sec INTEGER,next_at REAL,enabled INTEGER)')
                conn.execute('UPDATE auto_ads SET enabled=0 WHERE id=1')
            AUTO_AD_STATE.pop(cid,None)
            return admin_panel(api,cid)
        if cid == admin_id and value == 'admin:autoad_cancel':
            AUTO_AD_STATE.pop(cid,None); return admin_panel(api,cid)
        if cid == admin_id and value.startswith('admin:autoad_interval:'):
            state=AUTO_AD_STATE.get(cid)
            if not state or state.get('step')!='interval': return admin_panel(api,cid)
            hours=int(value.rsplit(':',1)[1]); import time
            with sg['db']() as conn:
                conn.execute('CREATE TABLE IF NOT EXISTS auto_ads (id INTEGER PRIMARY KEY,target TEXT,source_chat INTEGER,message_id INTEGER,interval_sec INTEGER,next_at REAL,enabled INTEGER)')
                conn.execute('INSERT OR REPLACE INTO auto_ads VALUES (1,?,?,?,?,?,1)',(state['target'],cid,state['message_id'],hours*3600,time.time()))
            AUTO_AD_STATE.pop(cid,None)
            return sg['send'](api,cid,f'✅ تم تشغيل الإعلان كل <b>{hours} ساعة</b>.',sg['kb']([[sg['btn']('⏹ إيقاف','admin:autoad_stop',style='danger')],[sg['btn']('↩️ لوحة الإدارة','admin')]]))
        if cid == admin_id and value == 'admin:broadcast':
            PENDING.discard(cid)
            BROADCAST_DRAFTS[cid] = {'step': 'target'}
            return sg['send'](
                api, cid,
                '📢 <b>إرسال رسالة جماعية</b>\n\nاختر الجمهور الذي تريد إرسال الإعلان له:',
                sg['kb']([
                    [sg['btn']('👥 جميع المستخدمين', 'broadcasttarget:all', style='primary')],
                    [sg['btn']('▶️ ضغطوا Start', 'broadcasttarget:start')],
                    [sg['btn']('⚡ أي نشاط داخل البوت', 'broadcasttarget:any')],
                    [sg['btn']('❌ إلغاء', 'admin:broadcast_cancel')]
                ])
            )
        if cid == admin_id and value.startswith('broadcasttarget:'):
            mode = value.split(':', 1)[1]
            if mode == 'all':
                PENDING.add(cid)
                BROADCAST_DRAFTS[cid] = {'step': 'ar', 'target_mode': 'all', 'minutes': None}
                return sg['send'](
                    api, cid,
                    '👥 <b>الإرسال لجميع المستخدمين</b>\n\nأرسل الآن النسخة العربية من الإعلان.',
                    sg['kb']([[sg['btn']('❌ إلغاء', 'admin:broadcast_cancel')]])
                )
            if mode in ('start', 'any'):
                BROADCAST_DRAFTS[cid] = {'step': 'time', 'target_mode': mode}
                label = 'ضغطوا Start' if mode == 'start' else 'لديهم أي نشاط'
                return sg['send'](
                    api, cid,
                    '🎯 <b>' + label + '</b>\n\nاختر الفترة الزمنية:',
                    sg['kb']([
                        [sg['btn']('10 دقائق', 'broadcasttime:10'), sg['btn']('30 دقيقة', 'broadcasttime:30')],
                        [sg['btn']('ساعة', 'broadcasttime:60'), sg['btn']('3 ساعات', 'broadcasttime:180')],
                        [sg['btn']('6 ساعات', 'broadcasttime:360'), sg['btn']('12 ساعة', 'broadcasttime:720')],
                        [sg['btn']('24 ساعة', 'broadcasttime:1440')],
                        [sg['btn']('↩️ رجوع', 'admin:broadcast')]
                    ])
                )
        if cid == admin_id and value.startswith('broadcasttime:'):
            try:
                minutes = int(value.split(':', 1)[1])
            except Exception:
                return admin_panel(api, cid)
            pending = BROADCAST_DRAFTS.get(cid) or {}
            mode = pending.get('target_mode')
            if mode not in ('start', 'any'):
                return action(api, cid, 'admin:broadcast')
            pending.update(step='ar', minutes=minutes)
            BROADCAST_DRAFTS[cid] = pending
            PENDING.add(cid)
            hours_label = (str(minutes) + ' دقيقة') if minutes < 60 else (('ساعة' if minutes == 60 else str(minutes // 60) + ' ساعات'))
            return sg['send'](
                api, cid,
                '✅ تم تحديد الجمهور خلال آخر <b>' + hours_label + '</b>.\n\nأرسل الآن النسخة العربية من الإعلان.',
                sg['kb']([[sg['btn']('❌ إلغاء', 'admin:broadcast_cancel')]])
            )
        if cid == admin_id and value == 'admin:broadcast_cancel':
            PENDING.discard(cid)
            BROADCAST_DRAFTS.pop(cid, None)
            return admin_panel(api, cid)
        return old_action(api, cid, value)

    def handle_receipt(api, message):
        if handle_wallet_credit_message(api, message):
            return True
        cid = message.get('chat', {}).get('id')
        pending = draft(cid) if cid == admin_id else None
        if pending and pending.get('awaiting_field') == 'custom_text':
            raw = (message.get('text') or message.get('caption') or '').strip()
            if not raw:
                sg['send'](api, cid, 'أرسل نص الإعلان في رسالة واحدة.')
                return True
            # Preserve Telegram custom/animated emoji IDs instead of flattening
            # them into ordinary Unicode emoji when the ad text is saved.
            source_message = message
            if message.get('caption') is not None and not message.get('text'):
                source_message = dict(message)
                source_message['text'] = message.get('caption') or ''
                source_message['entities'] = message.get('caption_entities') or []
            formatted = sg['description_message_html'](source_message, raw[:3500])
            tpl = merged_template(pending.get('template'))
            tpl['custom_text'] = formatted
            pending['template'] = tpl
            pending['awaiting_field'] = None
            save_draft(cid, pending)
            sg['send'](api, cid, '✅ تم حفظ نص الإعلان مع الأيقونات المتحركة.')
            return product_preview(api, cid, pending) or True
        if pending and pending.get('awaiting_photo'):
            photos = message.get('photo') or []
            if not photos:
                sg['send'](api, cid, 'أرسل الصورة كصورة عادية من تيليجرام، وليس كملف.')
                return True
            pending['photo'] = photos[-1]['file_id']
            pending.pop('awaiting_photo', None)
            save_draft(cid, pending)
            return product_preview(api, cid, pending) or True
        state=AUTO_AD_STATE.get(cid)
        if cid==admin_id and state:
            if state.get('step')=='target':
                target=(message.get('text') or '').strip()
                if not target or (not target.startswith('@') and not target.startswith('-100')):
                    sg['send'](api,cid,'أرسل <code>@معرف_القروب</code> أو رقم القروب الذي يبدأ بـ <code>-100</code>.'); return True
                try: api.call('getChat',chat_id=target)
                except Exception:
                    sg['send'](api,cid,'❌ لم أستطع الوصول للقروب. تأكد أن البوت مضاف وأن المعرف صحيح.'); return True
                state.update(step='message',target=target)
                sg['send'](api,cid,'✅ أرسل الآن الرسالة الدعائية. يمكن أن تكون نصًا أو صورة مع تعليق.'); return True
            if state.get('step')=='message':
                state.update(step='interval',message_id=message['message_id'])
                sg['send'](api,cid,'⏱ <b>اختر وقت التكرار:</b>',sg['kb']([[sg['btn']('كل ساعة','admin:autoad_interval:1'),sg['btn']('كل ساعتين','admin:autoad_interval:2')],[sg['btn']('كل 6 ساعات','admin:autoad_interval:6'),sg['btn']('كل 12 ساعة','admin:autoad_interval:12')],[sg['btn']('كل 24 ساعة','admin:autoad_interval:24')],[sg['btn']('❌ إلغاء','admin:autoad_cancel')]])); return True
        if cid == admin_id and cid in PENDING:
            text = message.get('text', '')
            if text.startswith('/'):
                PENDING.discard(cid)
                return False
            pending = BROADCAST_DRAFTS.setdefault(cid, {'step': 'ar'})
            if pending['step'] == 'ar':
                pending.update(step='en', ar=message['message_id'])
                sg['send'](api, cid, '🇺🇸 أرسل الآن النسخة الإنجليزية من نفس الإعلان. لن يُرسل شيء للعملاء حتى تصل النسختان.', sg['kb']([[sg['btn']('❌ إلغاء', 'admin:broadcast_cancel')]]))
                return True
            if not message.get('text') and not message.get('caption') and not message.get('photo'):
                sg['send'](api, cid, 'أرسل نصًا أو صورة مع تعليق للنسخة الإنجليزية.')
                return True
            pending['en'] = message['message_id']
            if not BROADCAST_LOCK.acquire(blocking=False):
                return sg['send'](api, cid, '⏳ يوجد إرسال جماعي جارٍ. انتظر اكتماله.') or True
            arabic_id, english_id = pending['ar'], pending['en']
            broadcast_target = {'target_mode': pending.get('target_mode', 'all'), 'minutes': pending.get('minutes')}
            PENDING.discard(cid)
            BROADCAST_DRAFTS.pop(cid, None)
            sg['send'](api, cid, '⏳ بدأ الإرسال بالخلفية. البوت سيبقى متاحًا للعملاء، وستصلك الإحصائية بعد الانتهاء.')
            def deliver():
                ok = failed = skipped = 0
                try:
                    with sg['db']() as conn:
                        prepare_broadcast_tables(conn)
                        excluded = {row[0] for row in conn.execute('SELECT cid FROM user_delivery_status WHERE departed=1')}
                    target_mode = broadcast_target.get('target_mode', 'all')
                    minutes = broadcast_target.get('minutes')
                    all_users = [u for u in _users() if u != admin_id]
                    if target_mode == 'all':
                        target_users = set(all_users)
                    else:
                        cutoff = (datetime.now() - timedelta(minutes=int(minutes or 0))).strftime('%Y-%m-%d %H:%M')
                        with sg['db']() as conn:
                            if target_mode == 'start':
                                rows = conn.execute(
                                    'SELECT DISTINCT cid FROM activity WHERE action=? AND created_at>=?',
                                    ('start', cutoff)
                                ).fetchall()
                            else:
                                rows = conn.execute(
                                    'SELECT DISTINCT cid FROM activity WHERE created_at>=?',
                                    (cutoff,)
                                ).fetchall()
                        target_users = {row[0] for row in rows}
                    users = [u for u in all_users if u > 0 and u in target_users and u not in excluded and ads_enabled(u)]
                    skipped = len([u for u in all_users if u in target_users]) - len(users)

                    def deliver_message(user_id):
                        if not ads_enabled(user_id):
                            return False
                        try:
                            selected = namespace['LANGS'].get(str(user_id), 'ar')
                            source_id = english_id if selected == 'en' else arabic_id
                            result = api.call('copyMessage', chat_id=user_id, from_chat_id=cid, message_id=source_id)
                            error = getattr(api, 'last_error', None)
                            departed = int(not result and error and error.get('code') == 403 and
                                           ('blocked by the user' in error.get('description', '') or
                                            'user is deactivated' in error.get('description', '')))
                            with sg['db']() as conn:
                                conn.execute('INSERT INTO user_delivery_status(cid,departed,updated_at) VALUES (?,?,?) ON CONFLICT(cid) DO UPDATE SET departed=excluded.departed, updated_at=excluded.updated_at',
                                             (user_id, departed, sg['now_saudi']()))
                            return bool(result)
                        except Exception as exc:
                            print('Broadcast delivery error:', type(exc).__name__, str(exc)[:150], flush=True)
                            return False

                    with ThreadPoolExecutor(max_workers=16, thread_name_prefix='message-broadcast') as pool:
                        futures = []
                        next_slot = time.monotonic()
                        for user_id in users:
                            now = time.monotonic()
                            if now < next_slot:
                                time.sleep(next_slot - now)
                            futures.append(pool.submit(deliver_message, user_id))
                            next_slot = max(next_slot + 0.04, time.monotonic())
                        for future in as_completed(futures):
                            try:
                                if future.result():
                                    ok += 1
                                else:
                                    failed += 1
                            except Exception as exc:
                                failed += 1
                                print('Broadcast future error:', type(exc).__name__, str(exc)[:150], flush=True)
                except Exception as exc:
                    print('Broadcast worker error:', type(exc).__name__, str(exc)[:150], flush=True)
                finally:
                    with sg['db']() as conn:
                        conn.execute('INSERT OR REPLACE INTO broadcast_stats(id,sent,failed,created_at) VALUES (1,?,?,?)', (ok, failed, sg['now_saudi']()))
                    sg['send'](api, cid, f'✅ <b>اكتمل الإرسال</b>\\n\\nوصلت: <b>{ok}</b>\\nتعذر: <b>{failed}</b>\\nمستبعدون سابقًا: <b>{skipped}</b>', sg['kb']([[sg['btn']('↩️ لوحة الإدارة', 'admin')]]))
                    BROADCAST_LOCK.release()
            threading.Thread(target=deliver, name='language-broadcast', daemon=True).start()
            return True
        return old_receipt(api, message)

    sg['admin_panel'] = admin_panel
    namespace['action'] = action
    namespace['handle_action'] = action
    namespace['handle_receipt'] = handle_receipt


def tick_auto_ads(api):
    import time, storefront as sg
    now=time.time()
    try:
        with sg.db() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS auto_ads (id INTEGER PRIMARY KEY,target TEXT,source_chat INTEGER,message_id INTEGER,interval_sec INTEGER,next_at REAL,enabled INTEGER)')
            row=conn.execute('SELECT target,source_chat,message_id,interval_sec,next_at FROM auto_ads WHERE id=1 AND enabled=1').fetchone()
        if not row or row[4]>now: return
        target,source_chat,message_id,interval_sec,_=row
        api.call('copyMessage',chat_id=target,from_chat_id=source_chat,message_id=message_id)
        with sg.db() as conn: conn.execute('UPDATE auto_ads SET next_at=? WHERE id=1',(now+interval_sec,))
    except Exception as exc:
        print('Auto ad error:',type(exc).__name__)

