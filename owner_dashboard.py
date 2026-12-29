"""Owner-only visitor reports and wallet-specific payment settings."""
from decimal import Decimal, InvalidOperation
import json
import sqlite3
import re
import secrets
import time

import payment_methods
import payment_mode
import owner_buttons
import wallet_deposits

STATE = 'dashboard_method'
BUILTINS = {key: spec[0] for key, spec in wallet_deposits.METHODS.items()}
BUILTINS['crypto'] = 'Crypto Pay'
LABELS = {'start':'بدء البوت', 'home':'الرئيسية', 'products':'المنتجات', 'wallet':'المحفظة',
          'topup':'شحن الرصيد', 'section':'فتح مجلد', 'view':'مشاهدة منتج',
          'message':'رسالة', 'tap':'ضغط زر', 'search':'البحث'}


def prepare(db):
    db.execute("""CREATE TABLE IF NOT EXISTS dashboard_visits(
        day TEXT, cid INTEGER, last_seen TEXT NOT NULL, last_event TEXT NOT NULL,
        interactions INTEGER NOT NULL, views INTEGER NOT NULL, PRIMARY KEY(day,cid))""")
    db.execute("""CREATE TABLE IF NOT EXISTS dashboard_methods(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, holder TEXT NOT NULL,
        account TEXT NOT NULL)""")
    db.execute('CREATE TABLE IF NOT EXISTS dashboard_hidden (method TEXT PRIMARY KEY)')


def observe(s, cid, route, is_message=False):
    """Only record a category, never form contents, search terms or payment data."""
    if not isinstance(cid, int) or cid <= 0 or cid == s.G.get('ADMIN_ID'):
        return
    route = route or ''
    if route.startswith(('item:', 'miniinfo:', 'options:')):
        kind = 'view'
    elif route.startswith('merchant:section:'):
        kind = 'section'
    elif route in ('merchant:shop', 'merchant:folders', 'products', '/shop', '/products'):
        kind = 'products'
    elif route.startswith('merchant:search'):
        kind = 'search'
    elif route in ('wallet', '/wallet'):
        kind = 'wallet'
    elif route.startswith(('wallet:topup','topup')):
        kind = 'topup'
    elif route in ('start','/start'):
        kind = 'start'
    elif route in ('home','enter_store'):
        kind = 'home'
    else:
        kind = 'message' if is_message else 'tap'
    try:
        _record(s, cid, kind)
    except sqlite3.Error as exc:
        # Analytics must never prevent a payment update from being processed.
        print('Dashboard tracking unavailable:',type(exc).__name__,flush=True)


def _record(s, cid, kind):
    now = s.now_saudi()
    with s.db() as db:
        prepare(db)
        db.execute("""INSERT INTO dashboard_visits VALUES(?,?,?,?,1,?)
            ON CONFLICT(day,cid) DO UPDATE SET last_seen=excluded.last_seen,
            last_event=excluded.last_event, interactions=interactions+1, views=views+excluded.views""",
                   (now[:10], cid, now, kind, int(kind == 'view')))
        db.execute("DELETE FROM dashboard_visits WHERE day < date(?, '-29 days')", (now[:10],))


def report(s, api, cid, page=0):
    today = s.now_saudi()[:10]
    with s.db() as db:
        prepare(db)
        daily, hits, views = db.execute("""SELECT COUNT(*),coalesce(sum(interactions),0),
            coalesce(sum(views),0) FROM dashboard_visits WHERE day=?""", (today,)).fetchone()
        weekly = db.execute("""SELECT count(DISTINCT cid) FROM dashboard_visits
            WHERE day BETWEEN date(?,'-6 days') AND ?""", (today,today)).fetchone()[0]
        total = db.execute('SELECT COUNT(DISTINCT cid) FROM dashboard_visits').fetchone()[0]
        pages = max(1,(total + 9)//10)
        page = min(page,pages-1)
        recent = db.execute("""SELECT cid, last_seen, last_event FROM dashboard_visits
            WHERE (cid,day) IN (SELECT cid,max(day) FROM dashboard_visits GROUP BY cid)
            ORDER BY last_seen DESC,rowid DESC LIMIT 10 OFFSET ?""", (page*10,)).fetchall()
    lines = ['📊 <b>لوحة التحكم</b>', f'زوار اليوم  <b>{daily}</b>     آخر ٧ أيام  <b>{weekly}</b>',
             f'تفاعلات اليوم  <b>{hits}</b>     مشاهدات المنتجات  <b>{views}</b>',
             '', '👥 <b>آخر الزوار</b>']
    for uid, stamp, kind in recent:
        name = s.G.get('_display_names',{}).get(uid, '')
        name = s.esc(' '.join(name.split())[:32])
        lines.append(f'{name} {s.customer_link(uid)} · {LABELS[kind]} · {stamp[5:]}')
    if not recent:
        lines.append('ما فيه تفاعلات مسجّلة بعد تفعيل اللوحة.')
    lines += ['', 'الزائر يُحسب مرة واحدة لكل فترة عند إرسال رسالة أو ضغط زر. المشاهدات تشمل فتح المنتج أكثر من مرة.',
              'بتوقيت الرياض · الإحصائيات من تفعيل اللوحة · آخر ٣٠ يومًا.']
    rows = []
    if pages > 1:
        rows.append([s.btn(title, f'dash:visits:{n}') for title,n in
                     [('السابق',page-1),(f'{page+1}/{pages}',page),('التالي',page+1)] if 0 <= n < pages])
    rows += [[s.btn('🔄 تحديث', f'dash:visits:{page}')],
             [s.btn('آخر التفاعلات المسجّلة', 'dash:recent')],
             [s.btn('📦 إدارة المنتجات والمخزون', 'inv:menu', style='primary')],
             [s.btn('تعديل زر رجوع المنتجات','ob:e:v:0:'+owner_buttons.token('nav_back'),style='primary')],
             [s.btn('إخفاء المنتجات','inv:hide'),s.btn('المخفي','inv:restore')],
             [s.btn('💳 تعديل المحفظة وطرق الدفع', 'dash:wallet', style='primary')],
             [s.btn('الرئيسية','home')]]
    return s.send(api,cid,'\n'.join(lines),s.kb(rows))


def recent_actions(s,api,cid):
    with s.db() as db:
        rows = db.execute("SELECT cid,action,created_at FROM activity WHERE cid>0 ORDER BY id DESC LIMIT 20").fetchall()
    lines = ['<b>آخر ٢٠ تفاعل مسجّل</b>', 'يشمل السجل المتاح قبل تفعيل اللوحة. قد يظهر الزائر أكثر من مرة.']
    for uid,action,stamp in rows:
        if uid == s.G.get('ADMIN_ID'):
            continue
        label = s.ACTIVITY_LABELS.get(action, 'تفاعل مع البوت')
        lines.append(f'{s.customer_link(uid)} · {s.esc(label)} · {s.esc(stamp)}')
    if len(lines)==2:
        lines.append('لا توجد تفاعلات مسجّلة.')
    return s.send(api,cid,'\n'.join(lines),s.kb([[s.btn('تحديث','dash:recent'),s.btn('رجوع','dash:home')]]))


def methods(s):
    with s.db() as db:
        prepare(db)
        payment_methods.prepare(db)
        # Only change the initial wallet menu. Preserve previous methods and
        # checkout settings, and honor later owner edits across restarts.
        if db.execute("""INSERT OR IGNORE INTO content_migrations(key,applied_at)
                         VALUES ('separate_deposit_methods_v1', datetime('now'))""").rowcount:
            db.execute("INSERT OR IGNORE INTO dashboard_hidden VALUES ('crypto')")
            db.execute("INSERT OR IGNORE INTO dashboard_hidden SELECT 'm'||id FROM payment_methods")
            db.execute("INSERT OR IGNORE INTO dashboard_hidden SELECT 'w'||id FROM dashboard_methods")
        hidden = {r[0] for r in db.execute('SELECT method FROM dashboard_hidden')}
        manual = db.execute('SELECT id,name,holder,account FROM payment_methods WHERE active=1 ORDER BY id').fetchall()
        added = db.execute('SELECT id,name,holder,account FROM dashboard_methods ORDER BY id').fetchall()
    entries = {key:(label,None) for key,label in BUILTINS.items()}
    for row in manual:
        entries['m'+str(row[0])] = (row[1], row[1:4])
    for row in added:
        entries['w'+str(row[0])] = (row[1],row[1:])
    return entries, hidden


def wallet_panel(s,api,cid):
    if payment_mode.stars_only():
        return s.send(api,cid,'الشحن اليدوي غير متاح في وضع النجوم فقط.',s.kb([[s.btn('رجوع','dash:home')]]))
    entries, hidden = methods(s)
    rows = [[s.btn('➕ إضافة طريقة دفع','dash:new',style='success')]]
    for key,(name,_) in entries.items():
        if key in hidden:
            rows.append([s.btn('إعادة · '+name[:52], 'dash:show:'+key)])
        else:
            rows.append([s.btn('إزالة · '+name[:52], 'dash:remove:'+key)])
    rows += [[s.btn('رجوع للوحة التحكم','dash:home')]]
    return s.send(api,cid,'<b>طرق شحن المحفظة</b>\nتظهر للعميل بعد اختيار مبلغ الشحن. الإزالة تخفي الطريقة من المحفظة فقط ويمكن إعادتها. لا تتغير طرق شراء المنتجات أو الطلبات السابقة.',s.kb(rows))


def clear(s,cid):
    with s.db() as db:
        db.execute('DELETE FROM admin_state WHERE cid=? AND action=?',(cid,STATE))


def message(s,api,msg):
    cid = msg.get('chat',{}).get('id')
    if not cid or cid != s.G.get('ADMIN_ID'):
        return False
    with s.db() as db:
        row = db.execute('SELECT value FROM admin_state WHERE cid=? AND action=?',(cid,STATE)).fetchone()
    if not row:
        return False
    text = (msg.get('text') or '').strip()
    if text.startswith('/') or text in s.G.get('MENU',{}) or payment_mode.stars_only():
        clear(s,cid)
        if text == '/cancel':
            wallet_panel(s,api,cid)
            return True
        return False
    draft = json.loads(row[0])
    if time.time() - draft['started'] > 600:
        clear(s,cid)
        s.send(api,cid,'انتهت المهلة بدون حفظ.',s.kb([[s.btn('رجوع','dash:wallet')]]))
        return True
    parts = [line.strip() for line in text.splitlines()]
    cancel = [s.btn('إلغاء','dash:wallet')]
    if len(parts)!=3 or not all(parts) or len(parts[0])>48 or max(map(len,parts))>150:
        s.send(api,cid,'أرسل ثلاثة أسطر بالترتيب. اسم الطريقة، اسم المستفيد، ثم رقم الحساب أو الآيبان.',s.kb([cancel]))
        return True
    nonce = secrets.token_hex(6)
    draft.update(parts=parts,nonce=nonce)
    with s.db() as db:
        db.execute('UPDATE admin_state SET value=? WHERE cid=? AND action=?',(json.dumps(draft),cid,STATE))
    details = payment_methods.details(s,dict(zip(('name','holder','account'),parts)))
    s.send(api,cid,'<b>معاينة قبل الإضافة</b>\nستظهر هذه البيانات للعملاء عند اختيار الطريقة.\n\n'+details,
           s.kb([[s.btn('تأكيد الإضافة','dash:save:'+nonce,style='success')],cancel]))
    return True


def manage(s,api,cid,data):
    if not cid or cid != s.G.get('ADMIN_ID'):
        return
    if data.startswith('dash:save:') and not payment_mode.stars_only():
        with s.db() as db:
            row = db.execute('SELECT value FROM admin_state WHERE cid=? AND action=?',(cid,STATE)).fetchone()
            draft = json.loads(row[0]) if row else {}
            if not draft.get('nonce') or data != 'dash:save:'+draft['nonce'] or time.time()-draft['started']>600:
                return s.send(api,cid,'انتهت صلاحية المعاينة. استخدم آخر معاينة.')
            prepare(db)
            if not db.execute('DELETE FROM admin_state WHERE cid=? AND action=? AND value=?',(cid,STATE,row[0])).rowcount:
                return
            db.execute('INSERT INTO dashboard_methods(name,holder,account) VALUES(?,?,?)',draft['parts'])
        return wallet_panel(s,api,cid)
    clear(s,cid)
    if data == 'dash:recent':
        return recent_actions(s,api,cid)
    if data == 'dash:home':
        return report(s,api,cid)
    if re.fullmatch(r'dash:visits:[0-9]{1,6}', data):
        return report(s,api,cid,int(data.split(':')[-1]))
    if payment_mode.stars_only() or data == 'dash:wallet':
        return wallet_panel(s,api,cid)
    if data == 'dash:new':
        with s.db() as db:
            db.execute('INSERT OR REPLACE INTO admin_state VALUES(?,?,?)',(cid,STATE,json.dumps({'started':time.time()})))
        return s.send(api,cid,'<b>إضافة تحويل يدوي</b>\nأرسل في رسالة واحدة ثلاثة أسطر\n١. اسم الطريقة\n٢. اسم المستفيد\n٣. رقم الحساب أو الآيبان\n\nاكتب بيانات الاستلام فقط، بدون كلمة مرور أو رمز تحقق أو بيانات بطاقة. ستراجع البيانات قبل نشرها.',
                      s.kb([[s.btn('إلغاء','dash:wallet')]]))
    match = re.fullmatch(r'dash:(show|remove|hide):([a-z0-9]+)',data)
    if not match:
        return
    op,key = match.groups()
    entries,_ = methods(s)
    if key not in entries:
        return wallet_panel(s,api,cid)
    if op=='remove':
        return s.send(api,cid,'إزالة «'+s.esc(entries[key][0])+'» من طرق شحن المحفظة؟',
                      s.kb([[s.btn('تأكيد الإزالة','dash:hide:'+key,style='danger'),s.btn('إلغاء','dash:wallet')]]))
    with s.db() as db:
        if op=='hide':
            db.execute('INSERT OR IGNORE INTO dashboard_hidden VALUES (?)',(key,))
        else:
            db.execute('DELETE FROM dashboard_hidden WHERE method=?',(key,))
    return wallet_panel(s,api,cid)


def amount(value):
    try:
        sar = Decimal(value)
        if sar.is_finite() and 0 < sar <= 5000 and sar == sar.quantize(Decimal('0.01')):
            return sar.quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError, TypeError):
        pass
    return None


def choices(s,api,cid,value):
    if payment_mode.stars_only():
        return s._blocked_notice(api,cid)
    sar = amount(value)
    if sar is None:
        return s.wallet_amounts(api,cid)
    entries,hidden = methods(s)
    rows = []
    for key,(label,_) in entries.items():
        if key in hidden:
            continue
        if key in wallet_deposits.METHODS:
            route = 'topupdeposit:' + key
            icon = 'pay_' + key
        elif key == 'crypto':
            route, icon = 'topupcrypto', 'pay_cryptopay'
        else:
            route = 'topupmanual:' + key[1:] if key.startswith('m') else 'topupowner:' + key[1:]
            icon = 'pay_custom_' + key[1:] if key.startswith('m') else 'pay_wallet'
        button = s.btn(label, f'{route}:{sar}', s.ui_icon(icon),style='success')
        if key in wallet_deposits.METHODS:
            button['_edit_key'] = 'deposit:' + key
        rows.append([button])
    text = (s.tr(cid,'💳 <b>إيداع</b>\n\nاختر طريقة الإيداع', '💳 <b>Deposit</b>\n\nChoose a deposit method') if rows else
            s.tr(cid,'لا توجد طرق شحن متاحة حاليًا.','No top-up methods are available right now.'))
    rows.append([wallet_deposits.home(s,cid)])
    return s.send(api,cid,text+f'\n\n<b>{sar} SAR / {sar/s.RATE:.2f} USD</b>',s.kb(rows))


def handle(s,api,cid,data):
    if data.startswith('dash:'):
        manage(s,api,cid,data)
        return True
    if cid and cid == s.G.get('ADMIN_ID'):
        clear(s,cid)
    if not data.startswith(('topupcrypto:', 'topupbybit:', 'topupmanual:', 'topupowner:',
                            'topupreceipt:', 'topupdeposit:', 'topupsend:')):
        return False
    if payment_mode.stars_only():
        s._blocked_notice(api,cid)
        return True
    if data.startswith('topupreceipt:'):
        # Keep pending transfers reviewable even when the method is later hidden.
        tid = data.partition(':')[2]
        with s.db() as db:
            changed = db.execute("""UPDATE wallet_topups SET status='receipt_pending'
                WHERE id=? AND cid=? AND status IN ('pending','receipt_pending')
                AND (method LIKE 'manual_%' OR method IN ('bybitid','bep20','trc20'))""",(tid,cid)).rowcount
            if changed:
                # A chat can only route the next receipt photo to one request.
                db.execute("""UPDATE wallet_topups SET status='pending'
                              WHERE cid=? AND id<>? AND status='receipt_pending'""",(cid,tid))
                db.execute('DELETE FROM custom_topup_state WHERE cid=?',(cid,))
                db.execute('DELETE FROM wallet_transfer_state WHERE cid=?',(cid,))
        if changed:
            s.send(api,cid,s.tr(cid,'📸 أرسل صورة إثبات التحويل للمراجعة.','Send a photo of your transfer receipt for review.'),
                   s.kb([[s.btn(s.tr(cid,'إلغاء','Cancel'), 'canceltopup:'+tid, style='danger')]]))
        else:
            s.send(api,cid,s.tr(cid,'هذا الطلب غير متاح أو سبق إرسال إيصاله.',
                                'This request is unavailable or its receipt was already submitted.'))
        return True
    parts = data.split(':')
    # Old Telegram messages can still open the retired nested Bybit menu.
    if parts[0] == 'topupbybit':
        choices(s,api,cid,parts[-1])
        return True
    if parts[0] == 'topupsend':
        with s.db() as db:
            row = db.execute("""SELECT amount_sar FROM wallet_topups
                                WHERE id=? AND cid=? AND method='bybit' AND status='pending'""",
                             (parts[-1],cid)).fetchone()
        choices(s,api,cid,row[0] if row else None)
        return True
    key = None
    if parts[0] == 'topupdeposit' and len(parts)==3 and parts[1] in wallet_deposits.METHODS:
        key = parts[1]
    elif parts[0] == 'topupcrypto' and len(parts)==2:
        key = 'crypto'
    elif parts[0] in ('topupmanual','topupowner') and len(parts)==3:
        key = ('w' if parts[0]=='topupowner' else 'm') + parts[1]
    entries,hidden = methods(s)
    sar = amount(parts[-1])
    if key not in entries or key in hidden or sar is None:
        choices(s,api,cid,parts[-1])
        return True
    if key in wallet_deposits.METHODS:
        wallet_deposits.start(s,api,cid,key,sar)
        return True
    if not key.startswith('w'):
        return False
    label, fields = entries[key]
    tid = secrets.token_hex(8)
    with s.db() as db:
        db.execute("INSERT INTO wallet_topups(id,cid,amount_sar,method,external_id,status) VALUES(?,?,?,?,NULL,'pending')",
                   (tid,cid,str(sar),'manual_'+key+' '+label))
    text = payment_methods.details(s,dict(zip(('name','holder','account'),fields)))
    text += f'\n\n<b>{sar} SAR / {sar/s.RATE:.2f} USD</b>\n'
    text += s.tr(cid,'بعد التحويل اضغط «تم التحويل» وأرسل صورة الإيصال للمراجعة.',
                 'After payment, tap Payment sent and submit your receipt for review.')
    s.send(api,cid,text,s.kb([[s.btn(s.tr(cid,'تم التحويل','Payment sent'),'topupreceipt:'+tid,
                                    payment_methods.transfer_icon(s),style='success')],
                              [s.btn(s.tr(cid,'رجوع','Back'),f'topup:{sar}')]]))
    return True
