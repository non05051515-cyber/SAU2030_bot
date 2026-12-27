"""Private inventory for Telegram's merchant catalogue."""
import re
import time
import owner_buttons as ob
import button_layout as bl

STATE='merchant_inventory'
PAGE=12


def prepare(c):
    c.execute("""CREATE TABLE IF NOT EXISTS merchant_inventory(
        pid TEXT PRIMARY KEY, enabled INTEGER NOT NULL, quantity INTEGER NOT NULL)""")


def state(c,pid):
    prepare(c)
    row=c.execute("SELECT enabled,quantity FROM merchant_inventory WHERE pid=?",(pid,)).fetchone()
    total,left=c.execute("SELECT count(*),count(*) FILTER (WHERE order_id IS NULL) FROM local_delivery_stock WHERE pid=?",(pid,)).fetchone()
    qty=left if total else (row[1] if row else 0)
    return bool(row and row[0] and qty),qty,bool(total)


def public(s,pid):
    with s.db() as c:
        active,qty,_=state(c,pid)
    return qty if active else 0


def install(s):
    original_stock,original_status=s.product_stock,s.in_stock
    def stock(pid):
        key=s.LEGACY.get(pid,pid)
        return public(s,key) if key.startswith('custom_') else original_stock(pid)
    def status(pid):
        key=s.LEGACY.get(pid,pid)
        return public(s,key)>0 if key.startswith('custom_') else original_status(pid)
    s.product_stock=stock
    s.in_stock=status


def entries(s,groups,scope):
    import merchant_catalog as mc
    ids=mc.mixed_items(groups) if scope=='all' else groups.get(scope,[])
    return ob._description_targets(s,'ar',ids)


def editor(s,api,cid,pid,label,back,notice='',return_to=None):
    with s.db() as c:
        active,qty,local=state(c,pid)
    preview=pid.startswith('mini_desc:')
    token=ob.token(pid)
    def button(title,op,color):
        return s.btn(title,'inv:'+op+':'+token+':'+back,style=color)
    text='<b>'+s.esc(label)+'</b>\n'+('🟢 متوفر' if active else '🔴 غير متوفر')
    text+='\nالعدد المحفوظ: <b>'+str(qty)+'</b> · المعروض: '+str(qty if active else 0)
    if preview:text+='\nمنتج للعرض فقط. إضافة المخزون هنا تزيد العدد ولا تفعّل الدفع.'
    elif s.amount(pid) is None:text+='\nالمنتج بلا سعر. التوفر يظهر للعملاء لكن الشراء يبقى مغلقًا.'
    if local:text+='\nالعدد محسوب من حسابات التسليم غير المباعة.'
    if notice:text+='\n\n'+notice
    rows=[[button('➕ إضافة مخزون','add','primary')],
          [button('🟢 متوفر','on','success'),button('🔴 غير متوفر','off','danger')],
          [button('📦 العدد · '+str(qty),'qty','primary')],
          [bl.nav_btn(s,cid,'nav_back',return_to or 'inv:list:'+back),s.btn('لوحة التحكم','dash:home')]]
    s.send(api,cid,text,s.kb(rows))


def save(c,pid,enabled,n):
    c.execute("INSERT OR REPLACE INTO merchant_inventory VALUES (?,?,?)",(pid,int(enabled and n>0),n))


def handle(s,api,cid,value):
    import merchant_catalog as mc
    admin=cid and cid==s.G.get('ADMIN_ID')
    private=value.startswith('inv:')
    if value.startswith(('item:','options:','buy:','miniinfo:')):
        key=value.split(':')[1]
        if value.startswith('miniinfo:') and key.isdigit() and int(key)<len(mc.MINI_PRODUCTS):
            key=mc.preview_description_id(int(key))
        if not s.product_visible(key):
            mc.folders(api,cid)
            return True
    if not admin:return private
    with s.db() as c:
        c.execute("DELETE FROM admin_state WHERE cid=? AND action=?",(cid,STATE))
    if not private and not value.startswith(('item:','miniinfo:')):return False
    if value=='inv:hide' or value.startswith(('inv:restore','inv:vis:')):
        return visibility(s,api,cid,value)
    groups=mc.folder_items()
    if not private:
        raw=value.split(':')[1]
        if value.startswith('miniinfo:'):
            if not raw.isdigit() or int(raw)>=len(mc.MINI_PRODUCTS):return False
            raw=mc.preview_description_id(int(raw))
        items=entries(s,groups,'all')
        for i,(pid,label) in enumerate(items):
            if pid==raw:
                editor(s,api,cid,pid,label,'all:'+str(i//PAGE),return_to=mc.return_route(cid))
                return True
        return False
    ob.clear(s,cid)
    import owner_dashboard
    owner_dashboard.clear(s,cid)
    if value=='inv:menu':
        rows=[[s.btn('إخفاء المنتجات','inv:hide',style='primary'),s.btn('المخفي','inv:restore')],
              [s.btn('كل المنتجات','inv:list:all:0',style='primary')]]
        buttons=[s.btn(ob._folder_label(s,k),'inv:list:'+k+':0') for k in groups]
        rows.extend(buttons[i:i+2] for i in range(0,len(buttons),2))
        s.send(api,cid,'📦 <b>إدارة مخزون البوت</b>\nاختر القسم ثم المنتج.',s.kb(rows+[[s.btn('رجوع','dash:home')]]))
        return True
    match=re.fullmatch(r'inv:(list|pick|add|qty|on|off):(?:([0-9a-f]{20}):)?([a-z_]+):([0-9]{1,4})',value)
    if not match:return True
    op,token,scope,index=match.groups()
    items=entries(s,groups,scope)
    page=min(int(index),max(0,(len(items)-1)//PAGE))
    back=scope+':'+str(page)
    if op=='list':
        rows=[]
        with s.db() as c:
            for pid,label in items[page*PAGE:(page+1)*PAGE]:
                active,n,_=state(c,pid)
                rows.append([s.btn(label[:55]+' · '+str(n),'inv:pick:'+ob.token(pid)+':'+back,style='success' if active else 'danger')])
        nav=[s.btn(t,'inv:list:'+scope+':'+str(i)) for t,i in [('السابق',page-1),('التالي',page+1)] if i>=0 and i*PAGE<len(items)]
        if nav:rows.append(nav)
        s.send(api,cid,'📦 اختر المنتج · '+str(page+1)+'/'+str(max(1,(len(items)+PAGE-1)//PAGE)),s.kb(rows+[[s.btn('المجلدات','inv:menu')]]))
        return True
    for pid,label in items:
        if ob.token(pid)==token:break
    else:return True
    notice=''
    with s.db() as c:
        c.execute('BEGIN IMMEDIATE')
        active,n,local=state(c,pid)
        if op=='off':
            save(c,pid,False,n)
        elif op=='on' and n:
            save(c,pid,True,n)
        elif op!='pick':
            if op=='qty' and local:
                notice='العدد تلقائي. استخدم إضافة مخزون لزيادة الحسابات.'
            elif op=='on' and local:
                notice='أضف حسابات أولًا.'
            elif op=='add' and c.execute("SELECT 1 FROM supplier_api WHERE pid=? AND enabled=1",(pid,)).fetchone():
                notice='هذا المنتج مرتبط بمورّد. استخدم العدد بدل رفع بيانات حسابات.'
            else:
                if op=='add' and pid.startswith('mini_desc:'):
                    op='increment'
                    prompt='أرسل عدد الوحدات المراد إضافتها.'
                elif op=='add':
                    prompt='أرسل الحسابات في رسالة واحدة، حساب أو كود في كل سطر.\n<code>email | password</code>\nالدفعة الأولى تستبدل العدد اليدوي. الحسابات تُحفظ للتسليم بعد الدفع.'
                else:
                    op='qty'
                    prompt='أرسل العدد الجديد. العدد الموجب يفعّل المنتج والصفر يوقفه.'
                c.execute("INSERT OR REPLACE INTO admin_state VALUES(?,?,?)",(cid,STATE,';'.join([op,token,back,str(int(time.time()))])))
                cancel='inv:pick:'+token+':'+back
                notice=None
    if notice is None:s.send(api,cid,prompt,s.kb([[s.btn('إلغاء',cancel)]]))
    else:editor(s,api,cid,pid,label,back,notice)
    return True


def fingerprint(line):
    first=re.split(r'[|:\s;,]',line.strip(),1)[0]
    return first.casefold() if '@' in first else line.strip()


def message(s,api,m):
    cid=m.get('chat',{}).get('id')
    if not cid or cid!=s.G.get('ADMIN_ID'):return False
    raw=(m.get('text') or '').strip()
    with s.db() as c:
        row=c.execute("SELECT value FROM admin_state WHERE cid=? AND action=?",(cid,STATE)).fetchone()
        if not row:return False
        if raw.startswith('/'):
            c.execute('DELETE FROM admin_state WHERE cid=?',(cid,))
            return False
    import merchant_catalog as mc
    op,token,back,stamp=row[0].split(';')
    if time.time()-int(stamp)>900:
        handle(s,api,cid,'inv:menu')
        return True
    for pid,label in entries(s,mc.folder_items(),'all'):
        if ob.token(pid)==token:break
    else:
        handle(s,api,cid,'inv:menu')
        return True
    notice=''
    with s.db() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('DELETE FROM admin_state WHERE cid=? AND action=? AND value=?',(cid,STATE,row[0])).rowcount:return True
        active,n,local=state(c,pid)
        if op=='add':
            lines=[line.strip() for line in raw.splitlines() if line.strip()]
            if not lines or len(lines)>200 or any(len(x)>1000 for x in lines):
                notice='لم يتم الحفظ. الحد ٢٠٠ سطر و١٠٠٠ حرف للسطر.'
            elif c.execute("SELECT 1 FROM supplier_api WHERE pid=? AND enabled=1",(pid,)).fetchone():
                notice='لم يتم الحفظ لارتباط المنتج بمورّد.'
            else:
                seen={fingerprint(content or email) for content,email in c.execute("SELECT content,email FROM local_delivery_stock WHERE pid=?",(pid,))}
                added=0
                for line in lines:
                    key=fingerprint(line)
                    if key in seen:continue
                    seen.add(key)
                    c.execute("INSERT INTO local_delivery_stock(pid,email,password,profile,content) VALUES (?,'','','',?)",(pid,line))
                    added+=1
                if added:save(c,pid,True,added)
                notice=f'أُضيف {added} · مكرر {len(lines)-added}'
        elif not local and re.fullmatch(r'\d{1,6}',raw):
            qty=int(raw)+(n if op=='increment' else 0)
            save(c,pid,qty>0,qty)
            notice='تم حفظ العدد.'
        else:notice='لم يتغير المخزون. اختر العدد وأرسل رقمًا فقط.'
    editor(s,api,cid,pid,label,back,notice)
    return True


def hidden_groups(mc, c):
    """Use current catalogue membership even for items hidden before folders existed."""
    groups={key:[] for key in mc.FOLDER_KEYS}
    previews={mc.preview_description_id(i):('other' if key=='direct' else key)
              for key,ids in mc.display_groups(include_hidden=True).items() for i in ids}
    rows=c.execute("""SELECT h.pid,h.label,p.name,p.category_id
        FROM owner_hidden_products h LEFT JOIN admin_products p ON p.pid=h.pid
        ORDER BY h.rowid DESC""")
    all_items=[]
    for pid,label,name,category in rows:
        item=(pid,label)
        all_items.append(item)
        keys=[previews.get(pid)] if pid.startswith('mini_desc:') else [category,mc.classify_ai_product(category,name)]
        for key in dict.fromkeys(k for k in keys if k in groups) or ['other']:
            groups[key].append(item)
    groups['all']=all_items
    return groups


def visibility(s,api,cid,value):
    """Keep one selection per owner. A stale keyboard cannot submit another draft."""
    import merchant_catalog as mc
    import json
    import secrets
    import payment_execution
    if not cid or cid!=s.G.get('ADMIN_ID'):return True
    root='inv:menu'
    start=value=='inv:hide' or value.startswith('inv:restore')
    if value.startswith('inv:restore'):
        with s.db() as c:
            c.execute("CREATE TABLE IF NOT EXISTS owner_hidden_products(pid TEXT PRIMARY KEY,label TEXT NOT NULL)")
            groups=hidden_groups(mc,c)
        scope=value.removeprefix('inv:restore:')
        if scope not in groups:
            buttons=[s.btn(ob._folder_label(s,key)+' · '+str(len(groups[key])), 'inv:restore:'+key)
                     for key in mc.FOLDER_KEYS]
            rows=[buttons[i:i+2] for i in range(0,len(buttons),2)]
            rows.append([s.btn('كل المخفي · '+str(len(groups['all'])),'inv:restore:all',style='primary')])
            rows.append([s.btn('رجوع','inv:menu')])
            s.send(api,cid,'📂 <b>المنتجات المخفية</b>\nاختر القسم لعرض منتجاته المخفية.',s.kb(rows))
            return True
        candidates=groups[scope]
        heading='كل المخفي' if scope=='all' else ob._folder_label(s,scope)
    if value=='inv:hide':
        candidates=entries(s,mc.folder_items(),'all')
    with s.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS owner_hidden_products(pid TEXT PRIMARY KEY,label TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS owner_visibility_draft(cid INTEGER PRIMARY KEY,draft TEXT NOT NULL)")
        c.execute('BEGIN IMMEDIATE')
        if start:
            restore=value.startswith('inv:restore:')
            draft=dict(heading=heading if restore else '',nonce=secrets.token_hex(5),restore=restore,items=candidates,selected=[],started=time.time())
            page=0
        else:
            row=c.execute("SELECT draft FROM owner_visibility_draft WHERE cid=?",(cid,)).fetchone()
            draft=json.loads(row[0]) if row else None
            match=re.fullmatch(r'inv:vis:([0-9a-f]{10}):(page|toggle|apply|clear):([0-9]{1,5})',value)
            if not match or not draft or match[1]!=draft['nonce'] or time.time()-draft['started']>3600:
                s.send(api,cid,'افتح قائمة التحديد من جديد.',s.kb([[s.btn('إدارة المخزون',root)]]))
                return True
            op,index=match[2],int(match[3])
            page=index
            selected=draft['selected']
            if op=='toggle':
                if index>=len(draft['items']):return True
                if index in selected:selected.remove(index)
                else:selected.append(index)
                page=index//PAGE
            elif op=='clear':
                selected.clear()
            elif op=='apply' and selected:
                chosen=[draft['items'][i] for i in selected]
                for pid,label in chosen:
                    if draft['restore']:
                        if not c.execute("DELETE FROM owner_hidden_products WHERE pid=?",(pid,)).rowcount:continue
                    else:
                        c.execute("INSERT OR REPLACE INTO owner_hidden_products VALUES(?,?)",(pid,label))
                    c.execute("INSERT OR REPLACE INTO product_visibility(pid,visible) VALUES(?,?)",(pid,int(draft['restore'])))
                c.execute("DELETE FROM owner_visibility_draft WHERE cid=?",(cid,))
                c.commit()
                text=('تم إظهار ' if draft['restore'] else 'تم إخفاء ')+str(len(chosen))+' من المنتجات. المخزون محفوظ.'
                s.send(api,cid,text,s.kb([[s.btn('إدارة المخزون',root),s.btn('المخفي','inv:restore')]]))
                return True
        c.execute('INSERT OR REPLACE INTO owner_visibility_draft VALUES(?,?)',(cid,json.dumps(draft)))
        c.commit()
        items=draft['items']
        chosen=set(draft['selected'])
        pages=max(1,(len(items)+PAGE-1)//PAGE)
        page=min(page,pages-1)
        prefix='inv:vis:'+draft['nonce']+':'
        rows=[]
        for i in range(page*PAGE,min(len(items),(page+1)*PAGE)):
            pid,label=items[i]
            enabled,qty,_=state(c,pid)
            rows.append([s.btn(('✅ ' if i in chosen else '▫️ ')+label[:52]+' · '+str(qty if enabled else 0),
                               prefix+'toggle:'+str(i),style='success' if enabled else 'danger')])
    if pages>1:
        rows.append([s.btn(t,prefix+'page:'+str(i)) for t,i in [('السابق',page-1),('التالي',page+1)] if 0<=i<pages])
    if chosen:
        label='إظهار المحدد' if draft['restore'] else 'إخفاء المحدد'
        rows.append([s.btn(label+' ('+str(len(chosen))+')',prefix+'apply:0',style='primary'),s.btn('مسح التحديد',prefix+'clear:'+str(page))])
    if draft['restore']:
        rows.append([s.btn('↩️ أقسام المخفي','inv:restore')])
    else:
        rows.append([s.btn('رجوع',root)])
    text=('المخفي · '+s.esc(draft.get('heading','كل المخفي')) if draft['restore'] else 'إخفاء المنتجات')+' · '+str(page+1)+'/'+str(pages)
    text+='\n'+('حدّد المنتجات من أي صفحة، ثم اضغط زر التنفيذ. المحدد: '+str(len(chosen)) if items else 'لا توجد منتجات مخفية في هذا القسم.')
    mid=getattr(payment_execution.EVENT,'message_id',None)
    if not start and mid and api.call('editMessageText',chat_id=cid,message_id=mid,text=text,reply_markup=s.kb(rows)):
        return True
    s.send(api,cid,text,s.kb(rows))
    return True
