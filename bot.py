"""SAU2030 DIGITAL Telegram bot — Arabic / English."""
import json,os,time,urllib.request,threading,http.client
import required_group
import animated_button_icons
import owner_buttons
import owner_dashboard
import customer_inbox
import telegram_payments
from pathlib import Path
BASE=Path(__file__).resolve().parent;CONFIG=json.loads((BASE/'catalog.json').read_text(encoding='utf-8'));ADMIN_ID=8386371522
class _AdminId(int):
 extra_ids=set(json.loads(Path('/data/admin_ids.json').read_text(encoding='utf-8'))) if Path('/data/admin_ids.json').exists() else set()
 def __eq__(self,other): return int.__eq__(self,other) or other in self.extra_ids
 __ne__=lambda self,other:not self.__eq__(other);__hash__=int.__hash__
ADMIN_ID=_AdminId(ADMIN_ID)
ADMIN_USERNAMES={'soqidai'}
def register_admin(user):
 try:
  if str((user or {}).get('username') or '').lower().lstrip('@') in ADMIN_USERNAMES: ADMIN_ID.extra_ids.add(int(user['id']));Path('/data/admin_ids.json').write_text(json.dumps(sorted(ADMIN_ID.extra_ids)),encoding='utf-8')
 except Exception: pass
USERS_FILE=Path(os.getenv('STORE_USERS_PATH','/data/users.json'));LANG_FILE=Path(os.getenv('STORE_LANG_PATH',str(USERS_FILE.with_name('languages.json'))));PENDING_RECEIPTS={};PENDING_ADMIN_DELIVERY={};PAYMENT_REVIEWS={}
ICONS={'chatgpt':'🤖','youtube':'▶️','canva':'🎨','gemini':'✨','capcut':'🎬','claude':'✳️','grok':'✖️','netflix':'📺','iptv':'📡'}
PRODUCTS={x['id']:dict(x,icon=ICONS.get(x['id'],'▫️')) for x in CONFIG['products']}
EN={'chatgpt':('ChatGPT','AI assistant for conversations, writing, and everyday tasks.'),'youtube':('YouTube','Enjoy YouTube without ads, background playback, offline downloads, and YouTube Music Premium benefits.'),'canva':('Canva','A design platform for creating graphics and visual content.'),'gemini':('Gemini','AI assistant for conversations, writing, and content analysis.'),'capcut':('CapCut','Video editing and content creation tool.'),'claude':('Claude','Choose the Claude product that suits you.'),'grok':('Grok','AI assistant for conversations and answering questions.'),'netflix':('NETFLIX','Netflix subscription for movies, series, and entertainment content.'),'iptv':('IPTV','IPTV subscriptions for watching content on supported devices.')}
CAPCUT={'capcut_6m':('CapCut Pro — حساب فردي لمدة 6 أشهر','CapCut Pro — Individual Account for 6 Months','46.88','حساب فردي لمدة 6 أشهر.\nضمان لمدة 3 أشهر.\nحساب مستقر للغاية.','Individual account for 6 months.\n3-month warranty.\nHighly stable account.'),'capcut_1m_1600':('CapCut Pro — شهر + 1600 وحدة ائتمان','CapCut Pro — 1 Month + 1600 Credits','13.69','اشتراك CapCut Pro لمدة شهر مع 1600 وحدة ائتمان.\nضمان كامل.','CapCut Pro for one month with 1600 credits.\nFull warranty.'),'capcut_1m':('CapCut Pro — شهر واحد','CapCut Pro — 1 Month','11.21','حساب Pro خاص لمدة 30 يومًا.\nيمكن استخدامه على جهازين كحد أقصى، مع ضمان كامل.\nيتم تسجيل الدخول أولًا إلى تطبيق الهاتف، ثم تطبيق سطح المكتب عبر QR.','Private Pro account for 30 days.\nCan be used on up to 2 devices with full warranty.\nSign in on the mobile app first, then the desktop app using QR.'),'capcut_7d':('CapCut Pro — 7 أيام','CapCut Pro — 7 Days','6.38','حساب CapCut لمدة 7 أيام.\nيمكن استخدامه على جهازين كحد أقصى، مع ضمان كامل.\nتتوفر طلبات مسبقة.','CapCut account for 7 days.\nCan be used on up to 2 devices with full warranty.\nPre-orders are available.')}
CLAUDE={'claude_pro':('إعادة شحن Claude Pro الرسمية لمدة شهر','Official Claude Pro Recharge — 1 Month'),'claude_api_500m':('Claude API — 500 مليون توكن — 6 أيام','Claude API — 500M Tokens — 6 Days'),'claude_api_100m':('Claude API — 100 مليون توكن — 3 أيام','Claude API — 100M Tokens — 3 Days'),'claude_api_50m':('Claude API — 50 مليون توكن — يومان','Claude API — 50M Tokens — 2 Days'),'claude_api_10m':('Claude API — 10 ملايين توكن — يوم واحد','Claude API — 10M Tokens — 1 Day')}
def jload(p,d):
 try:return json.loads(p.read_text(encoding='utf-8'))
 except:return d
LANGS=jload(LANG_FILE,{})
_USERS_CACHE=set(jload(USERS_FILE,[]))
_USERS_LOCK=threading.Lock()
_display_names = {}
def save_user(cid, user=None):
 if user and user.get('id') == cid:
  display = ' '.join(str(user.get(k) or '').strip() for k in ('first_name','last_name')).strip()
  _display_names[cid] = (display or user.get('username') or str(cid))[:100]
 if cid in _USERS_CACHE:return
 with _USERS_LOCK:
  if cid in _USERS_CACHE:return
  _USERS_CACHE.add(cid)
  try:USERS_FILE.write_text(json.dumps(sorted(_USERS_CACHE)),encoding='utf-8')
  except:pass
def lang(cid):return LANGS.get(str(cid),'ar')
def set_lang(cid,v):
 LANGS[str(cid)]=v
 try:LANG_FILE.write_text(json.dumps(LANGS),encoding='utf-8')
 except:pass
def tr(cid,a,e):return e if lang(cid)=='en' else a
def btn(t,c):return {'text':t,'callback_data':c}
class API:
 def __init__(self,t):
  self.t=t;self.u=f'https://api.telegram.org/bot{t}/';self._errors=threading.local();self._connections=threading.local()
  self._animated_button_icons={}
 @property
 def last_error(self):return getattr(self._errors,'value',None)
 def _conn(self):
  conn=getattr(self._connections,'telegram',None)
  if conn is None:
   conn=http.client.HTTPSConnection('api.telegram.org',timeout=40)
   self._connections.telegram=conn
  return conn
 def _reset_conn(self):
  conn=getattr(self._connections,'telegram',None)
  if conn:
   try:conn.close()
   except Exception:pass
  self._connections.telegram=None
 def load_animated_button_icons(self):
  candidates = animated_button_icons.CANDIDATES
  ids = list(dict.fromkeys(icon for family in candidates.values() for icon in family))
  stickers = self.call('getCustomEmojiStickers', custom_emoji_ids=ids)
  self._animated_button_icons = animated_button_icons.select_animated(stickers or [])
  unavailable = ', '.join(kind for kind in candidates if kind not in self._animated_button_icons)
  print(f'Animated button icons: {len(self._animated_button_icons)}/{len(candidates)} verified'
        + (f'; unavailable: {unavailable}' if unavailable else ''), flush=True)

 def button_markup(self, markup, cid=None):
  icons = self._animated_button_icons if CONFIG.get('custom_icons_enabled') else {}
  return owner_buttons.render(storefront, cid, markup, icons)

 def call(self, m, **d):
  markup = d.get('reply_markup')
  if not isinstance(markup, dict):
   return self._request(m, **d)
  markup = self.button_markup(markup, d.get("chat_id"))
  result = self._request(m, **dict(d, reply_markup=markup))
  error = self.last_error or {}
  description = error.get('description', '').lower()
  if result is None and error.get('code') == 400 and any(
      reason in description for reason in ('emoji', 'button_type_invalid', 'reply markup')):
   plain = animated_button_icons.without_icons(markup)
   if plain != markup:
    return self._request(m, **dict(d, reply_markup=plain))
  return result

 def _request(self,m,**d):
  self._errors.value=None
  body=json.dumps(d).encode()
  detail=''
  try:
   conn=self._conn()
   conn.request('POST',f'/bot{self.t}/'+m,body,{'Content-Type':'application/json','Connection':'keep-alive'})
   r=conn.getresponse();raw=r.read()
   payload=json.loads(raw.decode('utf-8','replace')) if raw else {}
   if 200 <= r.status < 300 and payload.get('ok'):
    return payload.get('result')
   detail=raw.decode('utf-8','replace')
   self._errors.value={'code':r.status,'description':payload.get('description',''),'retry_after':payload.get('parameters',{}).get('retry_after')}
   print('Telegram API error:',m,r.status,detail[:300],flush=True)
  except Exception as e:
   self._reset_conn()
   # Retry once on a fresh connection; stale keep-alive sockets are harmless.
   try:
    conn=self._conn()
    conn.request('POST',f'/bot{self.t}/'+m,body,{'Content-Type':'application/json','Connection':'keep-alive'})
    r=conn.getresponse();raw=r.read()
    payload=json.loads(raw.decode('utf-8','replace')) if raw else {}
    if 200 <= r.status < 300 and payload.get('ok'):
     return payload.get('result')
    detail=raw.decode('utf-8','replace')
    self._errors.value={'code':r.status,'description':payload.get('description',''),'retry_after':payload.get('parameters',{}).get('retry_after')}
   except Exception as retry_error:
    self._reset_conn()
    self._errors.value={'code':None,'description':str(retry_error)}
    print('Telegram API error:',m,type(retry_error).__name__,repr(retry_error),flush=True)
def send(a,c,t,k=None):
 d={'chat_id':c,'text':t,'parse_mode':'HTML'}
 if k:d['reply_markup']=k
 return a.call('sendMessage',**d)
def keyboard(c):
 en=lang(c)=='en';return {'keyboard':[[{'text':'🛍 Store' if en else '🛍 المتجر'},{'text':'🧾 My Orders' if en else '🧾 طلباتي'}],[{'text':'👛 Wallet' if en else '👛 المحفظة'},{'text':'📜 Transactions' if en else '📜 المعاملات'}],[{'text':'🛡 Warranty' if en else '🛡 الضمان'},{'text':'🌐 Language' if en else '🌐 اللغة'}]],'resize_keyboard':True,'is_persistent':True}
def show_start(a,c):
 storefront.start(a,c)
def show_language(a,c):send(a,c,'🌐 <b>Choose your language | اختر لغتك</b>',{'inline_keyboard':[[btn('🇸🇦 العربية','lang:ar'),btn('🇺🇸 English','lang:en')]]})
def pname(c,pid):return EN.get(pid,(PRODUCTS.get(pid,{}).get('name',pid),''))[0] if lang(c)=='en' else PRODUCTS.get(pid,{}).get('name',pid)
def show_products(a,c):
 rows=[];items=list(PRODUCTS.items())
 for i in range(0,len(items),3):
  row=[]
  for pid,p in items[i:i+3]:
   b=btn(pname(c,pid),f'product:{pid}');eid=p.get('custom_emoji_id')
   if CONFIG.get('custom_icons_enabled') and eid:b['icon_custom_emoji_id']=str(eid)
   row.append(b)
  rows.append(row)
 rows.append([btn(tr(c,'🏠 الرئيسية','🏠 Home'),'home')]);send(a,c,tr(c,'🛍 <b>المنتجات</b>\n\nاختر الخدمة:','🛍 <b>Products</b>\n\nChoose a service:'),{'inline_keyboard':rows})
def show_home(a,c):send(a,c,tr(c,'👋 أهلاً بك في <b>SAU2030 DIGITAL</b>\n\n🛍 متجر منتجات وخدمات الذكاء الاصطناعي والمنتجات الرقمية.\n💳 اشحن رصيدك ثم اشترِ المنتج وسيتم تنفيذ الطلب تلقائيًا عند توفره.\n📦 تابع طلباتك وتسليمك من زر «طلباتي».\n\nاختر القسم المطلوب:','👋 Welcome to <b>SAU2030 DIGITAL</b>\n\n🛍 AI services and digital products store.\n💳 Top up your balance, then purchase a product; orders are fulfilled automatically when available.\n📦 Track your orders and delivery from My Orders.\n\nChoose a section:'),keyboard(c));show_products(a,c)
def show_product(a,c,pid):
 p=PRODUCTS.get(pid)
 if not p:return show_products(a,c)
 if pid=='capcut':
  rows=[[btn(f"{x[1] if lang(c)=='en' else x[0]} — {x[2]} SAR",f'capcut:{k}')] for k,x in CAPCUT.items()];rows.append([btn(tr(c,'↩️ العودة إلى المنتجات','↩️ Back to Products'),'products')]);return send(a,c,tr(c,'🎬 <b>CapCut Pro | كاب كات برو</b>\n\nاختر المنتج المطلوب 👇','🎬 <b>CapCut Pro</b>\n\nChoose a product 👇'),{'inline_keyboard':rows})
 if pid=='claude':
  rows=[[btn(x[1] if lang(c)=='en' else x[0],f'claude:{k}')] for k,x in CLAUDE.items()];rows.append([btn(tr(c,'↩️ العودة إلى المنتجات','↩️ Back to Products'),'products')]);return send(a,c,tr(c,'✳️ <b>Claude | كلود</b>\n\nاختر المنتج المطلوب 👇','✳️ <b>Claude</b>\n\nChoose a product 👇'),{'inline_keyboard':rows})
 if pid=='chatgpt':return send(a,c,tr(c,'🤖 <b>ChatGPT Plus | شات جي بي تي بلس</b>\n\nاختر نوع الاشتراك المناسب لك.','🤖 <b>ChatGPT Plus</b>\n\nChoose your subscription type.'),{'inline_keyboard':[[btn(tr(c,'🔐 بلس شهر • حساب خاص','🔐 Plus 1 Month • Private Account'),'chatgpt_private')],[btn(tr(c,'📧 بلس شهر • على إيميلك','📧 Plus 1 Month • Your Email'),'chatgpt_email')],[btn(tr(c,'↩️ العودة إلى المنتجات','↩️ Back to Products'),'products')]]})
 en=lang(c)=='en';name=EN.get(pid,(p['name'],''))[0] if en else p['name'];desc=EN.get(pid,('',p.get('description','')))[1] if en else p.get('description','');price=(f"{p['price']} {'SAR' if en else p.get('currency','ر.س')}" if p.get('price') is not None else tr(c,'يُضاف لاحقاً','Coming soon'))
 send(a,c,f"{p['icon']} <b>{name}</b>\n💵 {tr(c,'السعر','Price')}: <b>{price}</b>\n\n💦 <b>{tr(c,'الوصف','Description')}:</b>\n{desc}",{'inline_keyboard':[[btn(tr(c,'🛒 شراء الآن','🛒 Buy Now'),f'buy:{pid}')],[btn(tr(c,'💬 الدعم الفني','💬 Support'),'support')],[btn(tr(c,'↩️ العودة إلى المنتجات','↩️ Back to Products'),'products')]]})
def show_capcut(a,c,pid):
 x=CAPCUT.get(pid)
 if not x:return show_product(a,c,'capcut')
 en=lang(c)=='en';send(a,c,f"🎬 <b>{x[1] if en else x[0]}</b>\n\n💵 {tr(c,'السعر','Price')}: <b>{x[2]} SAR</b>\n\n💦 <b>{tr(c,'الوصف','Description')}:</b>\n{x[4] if en else x[3]}",{'inline_keyboard':[[btn(tr(c,'🛒 شراء الآن','🛒 Buy Now'),f'buy:{pid}')],[btn(tr(c,'↩️ رجوع إلى CapCut','↩️ Back to CapCut'),'product:capcut')]]})
def show_claude(a,c,pid):
 x=CLAUDE.get(pid)
 if not x:return show_product(a,c,'claude')
 en=lang(c)=='en';title=x[1] if en else x[0]
 if pid=='claude_pro':body=tr(c,'رمز تفعيل رسمي (CDK) لاشتراك Claude Pro لمدة شهر. يجب ألا يكون لديك اشتراك نشط أو فواتير غير مدفوعة. الضمان للاشتراك فقط ولا يشمل حظر الحساب.','Official CDK activation for one month of Claude Pro. Your account must not have an active subscription or unpaid invoices. Warranty covers the subscription only and does not cover account bans.')
 else:body=tr(c,'متوافق مع Claude Dev وCursor وVS Code و9router وغيرها.','Compatible with Claude Dev, Cursor, VS Code, 9router and more.')
 send(a,c,f'✳️ <b>{title}</b>\n\n{body}',{'inline_keyboard':[[btn(tr(c,'🛒 طلب المنتج','🛒 Order Product'),f'buy:{pid}')],[btn(tr(c,'↩️ رجوع إلى Claude','↩️ Back to Claude'),'product:claude')]]})
def order_name(c,pid):
 if pid in CAPCUT:return CAPCUT[pid][1 if lang(c)=='en' else 0]
 if pid in CLAUDE:return CLAUDE[pid][1 if lang(c)=='en' else 0]
 if pid=='chatgpt_private':return tr(c,'ChatGPT Plus — حساب خاص','ChatGPT Plus — Private Account')
 if pid=='chatgpt_email':return tr(c,'ChatGPT Plus — على إيميلك','ChatGPT Plus — Your Email')
 return pname(c,pid)
def back(pid):
 for x in ('chatgpt','capcut','claude'):
  if pid.startswith(x+'_'):return 'product:'+x
 return 'product:'+pid
def pv(n):return os.getenv(n,'Not configured')
def show_payment(a,c,pid):
 bank={'text':tr(c,'تحويل بنكي — الراجحي','Bank Transfer — Al Rajhi'),'callback_data':f'paybank:{pid}','icon_custom_emoji_id':'5452024291472196683'};by={'text':'USDT — Bybit','callback_data':f'paybybit:{pid}','icon_custom_emoji_id':'5472387796574418157'};send(a,c,f"💳 <b>{tr(c,'اختر طريقة الدفع','Choose Payment Method')}</b>\n\n🛒 {tr(c,'المنتج','Product')}: <b>{order_name(c,pid)}</b>",{'inline_keyboard':[[bank],[by],[btn(tr(c,'↩️ رجوع','↩️ Back'),back(pid))]]})
def show_bank(a,c,pid):send(a,c,tr(c,f"🏦 <b>التحويل البنكي — مصرف الراجحي</b>\n\nاسم الحساب: <b>{pv('PAYMENT_BANK_HOLDER')}</b>\nرقم الحساب:\n<code>{pv('PAYMENT_BANK_ACCOUNT')}</code>\n\nالآيبان:\n<code>{pv('PAYMENT_BANK_IBAN')}</code>\n\n⚠️ تأكد من البيانات قبل التحويل.",f"🏦 <b>Bank Transfer — Al Rajhi</b>\n\nAccount holder: <b>{pv('PAYMENT_BANK_HOLDER')}</b>\nAccount number:\n<code>{pv('PAYMENT_BANK_ACCOUNT')}</code>\n\nIBAN:\n<code>{pv('PAYMENT_BANK_IBAN')}</code>\n\n⚠️ Verify the details before transferring."),{'inline_keyboard':[[btn(tr(c,'🟢 تم التحويل','🟢 Transfer Complete'),f'receipt:bank:{pid}')],[btn(tr(c,'↩️ طرق الدفع','↩️ Payment Methods'),f'buy:{pid}')]]})
def show_bybit(a,c,pid):send(a,c,tr(c,'🪙 <b>USDT — Bybit</b>\n\nاختر طريقة إرسال USDT:','🪙 <b>USDT — Bybit</b>\n\nChoose how to send USDT:'),{'inline_keyboard':[[btn('🟡 Bybit Pay',f'bybitid:{pid}')],[btn('🔴 USDT • TRON (TRC20)',f'trc20:{pid}')],[btn('🟡 USDT • BSC (BEP20)',f'bep20:{pid}')],[btn(tr(c,'↩️ طرق الدفع','↩️ Payment Methods'),f'buy:{pid}')]]})
def show_crypto(a,c,pid,kind):
 key={'bybitid':'PAYMENT_BYBIT_PAY_ID','trc20':'PAYMENT_USDT_TRC20','bep20':'PAYMENT_USDT_BEP20'}[kind];send(a,c,f"🪙 <b>USDT</b>\n\n{'Bybit Pay ID' if kind=='bybitid' else 'Wallet Address'}:\n<code>{pv(key)}</code>\n\n⚠️ {tr(c,'تأكد من الشبكة والمعرف قبل الإرسال.','Verify the network and address/ID before sending.')}",{'inline_keyboard':[[btn(tr(c,'🟢 تم التحويل','🟢 Transfer Complete'),f'receipt:{kind}:{pid}')],[btn('↩️ Bybit',f'paybybit:{pid}')]]})
def receipt(a,c,pid,m):PENDING_RECEIPTS[c]={'product':pid,'method':m};send(a,c,tr(c,'📸 <b>إرسال إثبات الدفع</b>\n\nأرسل الآن صورة إثبات التحويل.','📸 <b>Send Payment Proof</b>\n\nSend a photo of your payment receipt now.'))
def handle_receipt(a,m):
 c=m['chat']['id'];x=PENDING_RECEIPTS.get(c)
 if not x:return False
 if not m.get('photo'):send(a,c,tr(c,'📸 فضلاً أرسل صورة إثبات الدفع.','📸 Please send a photo of the payment receipt.'));return True
 u=m.get('from',{});review_id=str(int(time.time()*1000));PAYMENT_REVIEWS[review_id]={'customer':c,'product':x['product'],'method':x['method'],'lang':lang(c)}
 send(a,ADMIN_ID,f"🧾 <b>إثبات دفع جديد</b>\n🛒 {order_name(c,x['product'])}\n👤 {'@'+u['username'] if u.get('username') else 'بدون معرف'}\n🆔 <code>{c}</code>")
 a.call('forwardMessage',chat_id=ADMIN_ID,from_chat_id=c,message_id=m['message_id'])
 send(a,ADMIN_ID,'اختر الإجراء لهذا الطلب:',{'inline_keyboard':[[btn('✅ قبول',f'adminpay:accept:{review_id}'),btn('❌ رفض',f'adminpay:reject:{review_id}')]]})
 PENDING_RECEIPTS.pop(c,None);send(a,c,tr(c,'✅ تم استلام إثبات الدفع وإرساله للإدارة للمراجعة.','✅ Payment proof received and sent for review.'),keyboard(c));return True

def handle_admin_delivery(a,m):
 if m.get('chat',{}).get('id')!=ADMIN_ID:return False
 x=PENDING_ADMIN_DELIVERY.get(ADMIN_ID)
 if not x:return False
 customer=x['customer']
 if x.get('order_id') and getattr(storefront,'waiting_customer_input',lambda *args:False)(a,x['order_id']):
  send(a,ADMIN_ID,'الطلب بانتظار بيانات العميل قبل التنفيذ.')
  return True
 if x.get('order_id') and payment_execution.guard_delivery(storefront,x['order_id']):
  PENDING_ADMIN_DELIVERY.pop(ADMIN_ID,None)
  send(a,ADMIN_ID,'⚠️ التسليم اليدوي محظور لطلبات Pandora.')
  return True
 if x.get('review_id'):
  PENDING_ADMIN_DELIVERY.pop(ADMIN_ID,None)
  send(a,ADMIN_ID,'⚠️ يجب اعتماد الطلب من لوحة الطلبات قبل التسليم.')
  return True
 try:
  delivered=a.call('copyMessage',chat_id=customer,from_chat_id=ADMIN_ID,message_id=m['message_id'])
  if not delivered:raise RuntimeError('Delivery was not confirmed')
  if x.get('order_id'):
   with storefront.db() as conn:
    conn.execute('UPDATE orders SET status="delivered" WHERE id=?', (x['order_id'],))
   if hasattr(storefront,'sync_order'):storefront.sync_order(x['order_id'])
  if x.get('order_id') and hasattr(storefront,'bind_code_delivery'):
   storefront.bind_code_delivery(x['order_id'],m.get('text','') or m.get('caption',''))
   storefront.show_code_button(a,customer,x['order_id'])
  send(a,ADMIN_ID,'✅ تم إرسال الطلب للعميل وتسجيله كمُسلّم.')
 except Exception:
  send(a,ADMIN_ID,'❌ تعذر تأكيد التسليم. بقي الطلب بانتظار التسليم؛ أعد المحاولة.')
  return True
 PENDING_ADMIN_DELIVERY.pop(ADMIN_ID,None)
 return True
def action(a,c,x):
 if x.startswith('adminpay:') and c==ADMIN_ID:
  _,decision,rid=x.split(':',2)
  return payment_execution.legacy_review(storefront,a,c,decision,rid)
 if x.startswith('lang:'):
  set_lang(c,x.split(':',1)[1]);show_home(a,c)
 elif x in ('home','enter_store'):show_home(a,c)
 elif x=='start':storefront.start(a,c)
 elif x=='products':show_products(a,c)
 elif x=='language':show_language(a,c)
 elif x.startswith('product:'):show_product(a,c,x.split(':',1)[1])
 elif x.startswith('capcut:'):show_capcut(a,c,x.split(':',1)[1])
 elif x.startswith('claude:'):show_claude(a,c,x.split(':',1)[1])
 elif x in ('chatgpt_private','chatgpt_email'):send(a,c,f"🤖 <b>{order_name(c,x)}</b>\n\n{tr(c,'اشتراك Plus لمدة شهر. التفعيل بعد إتمام الطلب.','Plus subscription for one month. Activation after completing the order.')}",{'inline_keyboard':[[btn(tr(c,'🛒 طلب المنتج','🛒 Order Product'),f'buy:{x}')],[btn(tr(c,'↩️ رجوع','↩️ Back'),'product:chatgpt')]]})
 elif x.startswith('buy:'):PENDING_RECEIPTS.pop(c,None);show_payment(a,c,x.split(':',1)[1])
 elif x.startswith('paybank:'):show_bank(a,c,x.split(':',1)[1])
 elif x.startswith('paybybit:'):show_bybit(a,c,x.split(':',1)[1])
 elif x.startswith(('bybitid:','trc20:','bep20:')):k,p=x.split(':',1);show_crypto(a,c,p,k)
 elif x.startswith('receipt:'):_,m,p=x.split(':',2);receipt(a,c,p,m)
 elif x=='support':send(a,c,'Support:@m7mmd2030_1',keyboard(c))
 elif x=='wallet':send(a,c,tr(c,'👛 المحفظة غير مفعّلة حاليًا.','👛 Wallet is currently unavailable.'),keyboard(c))
 elif x=='api':send(a,c,tr(c,'🔗 سيتم إضافة إعدادات API لاحقاً.','🔗 API settings will be added later.'),keyboard(c))
 elif x=='warranty':send(a,c,tr(c,'🛡 سيتم إضافة سياسة الضمان هنا.','🛡 Warranty policy will be added here.'),keyboard(c))
MENU={'🛍 المتجر':'merchant:shop','🛍 Store':'merchant:shop','🧾 طلباتي':'myorders','🧾 My Orders':'myorders','📜 المعاملات':'wallet','📜 Transactions':'wallet','🔑 مفاتيح API':'api','🔑 API Keys':'api','💎 الإحالات':'referrals','💎 Referrals':'referrals','🚀 ابدأ':'start','🚀 Start':'start','🛍 المنتجات':'products','🛍 Products':'products','💬 الدعم':'support','💬 Support':'support','👛 المحفظة':'wallet','👛 Wallet':'wallet','🔗 API':'api','🛡 الضمان':'warranty','🛡 Warranty':'warranty','🌐 اللغة':'language','🌐 Language':'language'}
def _run_embedded_capcut_sync():
 import pandora_catalog_sync
 pandora_catalog_sync.run()

_RUNTIME_INITIALIZED = False
def _initialize_runtime():
 global _RUNTIME_INITIALIZED
 if _RUNTIME_INITIALIZED:
  return
 apply_requested_catalog_updates()
 import merchant_catalog
 merchant_catalog.setup()
 apply_business_seat_price(merchant_catalog)
 merchant_catalog.install(globals())
 threading.Thread(target=warm_arabic_descriptions,daemon=True).start()
 _RUNTIME_INITIALIZED = True

STORE_COMMANDS = [
 {'command':'start', 'description':'ابدأ | Start'},
 {'command':'products', 'description':'المنتجات | Products'},
 {'command':'wallet', 'description':'المحفظة | Wallet'},
 {'command':'orders', 'description':'طلباتي | My orders'},
 {'command':'referrals', 'description':'الإحالات | Referrals'},
 {'command':'support', 'description':'الدعم | Support'},
 {'command':'language', 'description':'اللغة | Language'},
]


def sync_store_menu(api, chat_id=None):
 scope = {'chat_id': int(chat_id)} if chat_id else {}
 label = 'private' if scope else 'default'
 desired = welcome_editor.chat_menu_button()
 current = api.call('getChatMenuButton', **scope) or {}
 if current.get('type') == desired['type']:
  print('Command menu verified:', label, True, flush=True)
  return True
 changed = api.call('setChatMenuButton', menu_button=desired, **scope)
 current = api.call('getChatMenuButton', **scope) or {}
 if changed and current.get('type') != desired['type']:
  # Telegram may still return the preceding menu immediately after a write.
  time.sleep(3)
  current = api.call('getChatMenuButton', **scope) or {}
 ok = current.get('type') == desired['type']
 print('Command menu verified:', label, ok, 'type:', current.get('type'), flush=True)
 return ok


def sync_store_commands(api, chat_id=None):
 scope = {'scope': {'type': 'chat', 'chat_id': int(chat_id)}} if chat_id else {}
 current = api.call('getMyCommands', **scope)
 if current != STORE_COMMANDS:
  api.call('setMyCommands', commands=STORE_COMMANDS, **scope)
  current = api.call('getMyCommands', **scope)
 ok = current == STORE_COMMANDS
 print('Command list verified:', 'private' if scope else 'default', ok, flush=True)
 return ok


_default_menu_ready = threading.Event()


def configure_store_menus(api):
 # Verify both scopes independently. Only retry settings Telegram hasn't confirmed.
 scopes = [None, ADMIN_ID] if ADMIN_ID else [None]
 commands = menus = scopes
 for delay in (0, 30, 90):
  if delay:
   time.sleep(delay)
  commands = [cid for cid in commands if not sync_store_commands(api, cid)]
  menus = [cid for cid in menus if not sync_store_menu(api, cid)]
  if None not in menus:
   _default_menu_ready.set()
  if not commands and not menus:
   break


def main():
 _initialize_runtime()
 if os.getenv('STOREFRONT_MODE') == 'notifications':
  import notification_bot
  return notification_bot.main()
 t=(os.getenv('BOT_TOKEN') or '').strip()
 if not t:raise RuntimeError('BOT_TOKEN missing')
 a=API(t)
 # Telegram can keep a separate localized bot name for Arabic users.
 # Keep it aligned with the owner-confirmed public name.
 a.call('setMyName',name='SOQID.AI',language_code='ar')
 # This bot uses getUpdates polling; remove any stale webhook first.
 a.call('deleteWebhook',drop_pending_updates=False)
 import threading
 threading.Thread(target=configure_store_menus,args=(a,),name='store-menu',daemon=True).start()
 if 'broadcast_new_products' in globals():broadcast_new_products(a)
 # Keep maintenance/broadcast work off the message polling path.
 # One worker preserves the original ordering and prevents overlapping ticks.
 def maintenance_loop():
  # Keep all background services, but avoid hammering SQLite every 2 seconds.
  jobs=[('pandora_stock_notifications',pandora_stock_notifications.tick,30),('supplier_orders',globals().get('tick_supplier_orders'),15),('customer_activity',storefront.tick_customer_activity,2),('stock_alerts',globals().get('tick_stock_alerts'),5),('channel_catalog',globals().get('tick_channel_catalog'),5),('auto_ads',globals().get('tick_auto_ads'),10),('product_broadcast',globals().get('tick_product_broadcast'),5),('subscriptions',globals().get('tick_subscriptions'),60),('order_inputs',globals().get('tick_order_inputs'),10),('email_codes',globals().get('tick_email_codes'),15)]
  last={}
  while True:
   now=time.monotonic()
   for name, fn, interval in jobs:
    if fn and now-last.get(name,0)>=interval:
     last[name]=now
     try:fn(a)
     except Exception as e:print('Maintenance error',name,type(e).__name__,str(e),flush=True)
   time.sleep(0.5)
 import threading
 threading.Thread(target=a.load_animated_button_icons,name='button-icons',daemon=True).start()
 threading.Thread(target=maintenance_loop,name='bot-maintenance',daemon=True).start()
 threading.Thread(target=_run_embedded_capcut_sync,daemon=True).start()
 import payment_diagnostics
 payment_diagnostics.report(storefront)
 print('Owner dashboard ready, wallet mode:',_pm.payment_mode(),flush=True)
 print('Wallet deposit recipients with matching QR:', owner_dashboard.wallet_deposits.ready_count(), flush=True)
 print('VEXA callback handler:', action.__module__ + '.' + action.__qualname__, flush=True)
 offset=0;print('Bot running...',flush=True)
 last_poll_log=0
 while True:
  try:
   updates=a.call('getUpdates',offset=offset,timeout=25,allowed_updates=['message','callback_query','pre_checkout_query'])
   if updates is None:
    print('Polling failed; retrying',flush=True)
    time.sleep(2)
    continue
   if updates or time.time()-last_poll_log>120:
    print('Polling alive; updates:',len(updates),'offset:',offset,flush=True)
    last_poll_log=time.time()
   for u in updates:
    offset=u['update_id']+1
    if 'pre_checkout_query' in u:
     telegram_payments.precheckout(a,u['pre_checkout_query']);continue
    if 'callback_query' in u:
     q=u['callback_query']
     # Acknowledge the Telegram button press without blocking the actual action.
     # This removes one full network round-trip from every button click.
     threading.Thread(target=a.call,args=('answerCallbackQuery',),kwargs={'callback_query_id':q['id']},daemon=True).start()
     c=q.get('message',{}).get('chat',{}).get('id')
     if c:
      register_admin(q.get('from'));save_user(c, q.get('from'))
      data=q.get('data','home')
      payment_execution.EVENT.message_id=q.get('message',{}).get('message_id')
      # Record the customer action before extension handlers can consume it.
      # Only log actions that reach the customer-facing bot, not admin actions.
      if c==ADMIN_ID or required_group.approved(c):
       if c > 0 and c == q.get('from', {}).get('id'):
        owner_dashboard.observe(storefront,c,data)
       storefront.track_customer_activity(q.get('from', {}).get('id'), value=data)
      if customer_inbox.action(a,c,data):continue
      if telegram_payments.action(a,c,data):continue
      if data in ('ads:stop','ads:resume'):
       action(a,c,data);continue
      if data=='required_group:verify':
       if required_group.verify(a,c) and not channel_catalog.resume(a,c):storefront.start(a,c)
      elif c==ADMIN_ID or required_group.approved(c):
       if c==ADMIN_ID:
        with storefront.db() as state_db:
         state_db.execute('DELETE FROM admin_state WHERE cid=? AND action=?',(c,owner_stock.STATE))
       if owner_buttons.action(storefront,a,c,data):continue
       if data in ('home','enter_store'):
        storefront.home(a,c);continue
       if data=='settings:lang':
        storefront.settings(a,c,'lang');continue
       if data.startswith('setlang:'):
        chosen=data.split(':',1)[1]
        if chosen in ('ar','en'):
         with storefront.db() as conn:
          conn.execute('INSERT OR IGNORE INTO preferences(cid) VALUES (?)',(c,))
          conn.execute('UPDATE preferences SET lang=?,currency=? WHERE cid=?',(chosen,'SAR' if chosen=='ar' else 'USD',c))
         storefront.home(a,c)
        continue
       action(a,c,data)
      else:required_group.prompt(a,c)
     continue
    m=u.get('message',{});c=m.get('chat',{}).get('id')
    if not c or m.get('chat',{}).get('type')!='private':continue
    register_admin(m.get('from'));save_user(c, m.get('from'));txt=m.get('text','');command=(txt.split(maxsplit=1)[0].split('@',1)[0].lower() if txt.startswith('/') else '')
    # Record incoming messages, including receipts and completed payment updates,
    # before specialist handlers consume them.
    if owner_stock.message(storefront,a,m):continue
    owner_dashboard.observe(storefront,c,command or MENU.get(owner_buttons.original_reply(txt),''),True)
    storefront.track_customer_activity(m.get('from', {}).get('id'), message=m)
    if telegram_payments.paid(a,m):continue
    # A payment receipt photo takes precedence over stale product-input prompts.
    if m.get('photo'):
     with storefront.db() as receipt_db:
      awaiting_receipt=receipt_db.execute("""SELECT 1 FROM receipts WHERE cid=?
       UNION ALL SELECT 1 FROM wallet_topups WHERE cid=? AND status='receipt_pending'
       LIMIT 1""",(c,c)).fetchone()
     if awaiting_receipt and storefront.receipt(a,m):continue
    if owner_dashboard.message(storefront,a,m):continue
    if owner_buttons.message(storefront,a,m):continue
    txt=owner_buttons.original_reply(txt)
    if not txt.startswith('/start') and 'handle_order_input' in globals() and handle_order_input(a,m):continue
    customer_inbox.capture(m)
    if txt.startswith('/start'):channel_catalog.remember(c,txt)
    if c!=ADMIN_ID and not required_group.approved(c):
     if txt.startswith('/start'):
      required_group.prompt(a,c)
     else:required_group.prompt(a,c)
     continue
    if txt.startswith('/start'):
     # Repair the owner override or a stale global menu without delaying the welcome.
     if c==ADMIN_ID or not _default_menu_ready.is_set():
      threading.Thread(target=sync_store_menu,args=(a,c),daemon=True).start()
     # /start always escapes any stuck admin/input state and shows welcome.
     try:
      with storefront.db() as state_db:state_db.execute('DELETE FROM admin_state WHERE cid=?',(c,))
     except Exception:pass
     if channel_catalog.resume(a,c):continue
     parts=txt.split(maxsplit=1)
     if len(parts)>1 and parts[1].startswith('ref_') and 'register_referral' in globals():register_referral(c,parts[1][4:])
     storefront.start(a,c);continue
    if storefront.catalog_search_input(a,m):continue
    if storefront.handle_admin_text(a,m) or ('handle_private_message' in globals() and handle_private_message(a,m)):continue
    if pandora_stock_notifications.import_message(a,m):continue
    if customer_inbox.handle(a,m):continue
    if local_delivery.handle_text(storefront,a,m):continue
    if handle_admin_delivery(a,m):continue
    if 'handle_info_icon' in globals() and handle_info_icon(a,m):continue
    if 'handle_info_warranty' in globals() and handle_info_warranty(a,m):continue
    if 'handle_admin_product' in globals() and handle_admin_product(a,m):continue
    if storefront.handle_admin_text(a,m):continue
    if handle_receipt(a,m):continue
    if txt.startswith('/start'):
     parts=txt.split(maxsplit=1)
     if len(parts)>1 and parts[1].startswith('ref_') and 'register_referral' in globals():register_referral(c,parts[1][4:])
     storefront.start(a,c)
    elif txt=='/pandoraicons' and c==ADMIN_ID:pandora_stock_notifications.begin_import(a,c)
    elif command in ('/shop','/products'):action(a,c,'merchant:shop')
    elif command=='/wallet':action(a,c,'wallet')
    elif command=='/orders':action(a,c,'myorders')
    elif command=='/profile':action(a,c,'wallet')
    elif command=='/referrals':action(a,c,'referrals')
    elif command=='/api':action(a,c,'api')
    elif command=='/support':action(a,c,'support')
    elif command=='/supplier':action(a,c,'support')
    elif command=='/currency':action(a,c,'settings:currency')
    elif command=='/language':action(a,c,'settings:lang')
    elif txt in MENU:action(a,c,MENU[txt])
    else:show_home(a,c)
  except KeyboardInterrupt:break
  except Exception as e:
   import traceback
   traceback.print_exc()
   print('Error:',e,flush=True)
   time.sleep(3)
import storefront
from storefront import install
install(globals())

# Load optional store extensions here too, so they work even when the host
# starts bot.py directly instead of using runner.py.
import iptv_extension
import broadcast_admin
import chatgpt_extension
# IPTV installs its category helpers when imported; preserve its callback
# handler before adding the admin and ChatGPT handlers.
action = iptv_extension.action
handle_action = action
broadcast_admin.install(globals())
chatgpt_extension.install(globals())
import pandora_home
import button_layout
button_layout.install(storefront)
pandora_home.install(storefront)
tick_auto_ads = broadcast_admin.tick_auto_ads
tick_product_broadcast = broadcast_admin.tick_product_broadcast

import channel_catalog
channel_catalog.install(globals())
import product_options
product_options.install(storefront, globals())

import welcome_editor
welcome_editor.install(globals())

import payment_execution
payment_execution.install(storefront, globals())

import local_delivery

import pandora_stock_notifications

import product_announcements
product_announcements.install(globals())

import product_details
product_details.install(storefront, globals())

import subscriptions
subscriptions.install(storefront, globals())

import order_inputs
order_inputs.install(storefront, globals())

import email_codes
email_codes.install(storefront, globals())

import private_messages
private_messages.install(globals())

import category_codes
category_codes.install(storefront, globals())

import loyalty
loyalty.install(storefront, globals())
import product_order
product_order.install(storefront, globals())

import button_icons
button_icons.install(storefront, globals())
import sync_client
sync_client.install(storefront, globals())

def warm_arabic_descriptions():
 try:
  sources={}
  for pid,variant in storefront.VARIANTS.items():
   descriptions=variant.get('description',{})
   if isinstance(descriptions,dict):sources[pid]=descriptions.get('ar') or descriptions.get('en') or ''
  with storefront.db() as conn:
   for pid,description in conn.execute('SELECT pid,description FROM admin_products'):
    sources[pid]=description or sources.get(pid,'')
   for pid,value in conn.execute("SELECT pid,value FROM product_text WHERE field='description' ORDER BY CASE lang WHEN 'ar' THEN 1 ELSE 0 END"):
    if value:sources[pid]=value
  translated=failed=0
  for pid,source in sources.items():
   if source and not storefront.re.search(r'[\u0621-\u064a]',source):
    result=storefront.text_override(pid,'description','ar',source)
    if storefront.re.search(r'[\u0621-\u064a]',result):translated+=1
    else:
     failed+=1
     # Avoid repeatedly hitting an unavailable provider.
     if failed>=3:break
  print('Arabic descriptions warmup:',translated,'translated;',failed,'unavailable',flush=True)
 except Exception as exc:print('Arabic descriptions warmup error:',type(exc).__name__,flush=True)


def apply_business_seat_price(catalog):
 """Set only the one-seat listing once. Subsequent owner price edits win."""
 key = 'soqid_business_single_450_20261230'
 name = 'ChatGPT Business — 1 Official Seat 🚀'
 index = next((i for i, item in enumerate(catalog.MINI_PRODUCTS) if item[0] == name), None)
 if index is None:
  return
 pid = catalog.preview_description_id(index)
 with storefront.db() as conn:
  if conn.execute('INSERT OR IGNORE INTO content_migrations(key,applied_at) VALUES (?,?)',
                  (key, storefront.now_saudi())).rowcount:
   conn.execute('INSERT OR REPLACE INTO product_prices(pid,value,currency) VALUES (?,?,?)',
                (pid, '4.50', 'USD'))


def apply_requested_catalog_updates():
 """Create the legacy Apple Pay SKU without adding inventory to a fresh store."""
 key = 'chatgpt_plus_apple_pay_20261111_v1'
 pid = 'custom_chatgpt_plus_applepay'
 ar_name = 'شات جي بي تي بلس Apple Pay'
 en_name = 'ChatGPT Plus Apple Pay'
 ar_description = 'اشتراك ChatGPT Plus لمدة شهر.\nالضمان: ٢٩ يومًا.\nتم تفعيل الاشتراك عن طريق Apple Pay.'
 en_description = 'ChatGPT Plus subscription for one month.\nWarranty: 29 days.\nActivated through Apple Pay.'
 with storefront.db() as conn:
  if not conn.execute('SELECT 1 FROM content_migrations WHERE key=?', (key,)).fetchone():
   conn.execute('INSERT INTO admin_products(pid,name,description,price_sar,available,created_at,category_id,price_usd,stock) VALUES (?,?,?,?,?,?,?,?,?)',
                (pid, ar_name, ar_description, str(storefront.Decimal('4.00') * storefront.RATE), 0, storefront.now_saudi(), 'ai_accounts', '4.00', 0))
   for field,lang,value in [('name','ar',ar_name),('name','en',en_name),('description','ar',ar_description),('description','en',en_description)]:
    conn.execute('INSERT INTO product_text(pid,field,lang,value) VALUES (?,?,?,?)', (pid,field,lang,value))
   conn.execute('INSERT INTO product_info_display(pid,show_price,show_stock,show_warranty,warranty) VALUES (?,1,1,1,?)', (pid,'29 days / ٢٩ يومًا'))
   conn.execute('INSERT INTO content_migrations(key,applied_at) VALUES (?,?)', (key,storefront.now_saudi()))
  row = conn.execute('SELECT category_id,price_usd,stock FROM admin_products WHERE pid=?',(pid,)).fetchone()
 print('Owner catalog update verified:',pid,row,flush=True)


def apply_chatgpt_stock_update():
 """Apply the owner's stock change once, without replenishing stock on restart."""
 key = 'chatgpt_only_applepay_stock_20261111_v1'
 apple = 'custom_chatgpt_plus_applepay'
 with storefront.db() as conn:
  ids = {pid for pid, variant in storefront.VARIANTS.items() if variant.get('category') == 'chatgpt'}
  ids.update(row[0] for row in conn.execute('SELECT pid FROM admin_products WHERE category_id=?', ('chatgpt',)))
  if apple not in ids:
   raise RuntimeError('Apple Pay product missing from ChatGPT category')
  if not conn.execute('SELECT 1 FROM content_migrations WHERE key=?', (key,)).fetchone():
   for pid in sorted(ids):
    qty = 0
    conn.execute('INSERT OR REPLACE INTO product_stock_overrides(pid,stock) VALUES (?,?)', (pid,qty))
    conn.execute('INSERT OR REPLACE INTO product_availability(pid,available) VALUES (?,?)', (pid,int(qty > 0)))
    conn.execute('UPDATE admin_products SET stock=?,available=? WHERE pid=?', (qty,int(qty > 0),pid))
   conn.execute('INSERT INTO content_migrations(key,applied_at) VALUES (?,?)', (key,storefront.now_saudi()))
  rows = [(pid, conn.execute('SELECT stock FROM product_stock_overrides WHERE pid=?',(pid,)).fetchone()[0],
                conn.execute('SELECT available FROM product_availability WHERE pid=?',(pid,)).fetchone()[0])
          for pid in sorted(ids)]
 print('ChatGPT stock update verified:',rows,flush=True)

_initialize_runtime()
# Older Telegram messages and reply keyboards can still target the retired panel.
storefront.admin_panel = storefront.home
import owner_stock
owner_stock.install(storefront)
owner_buttons.install(storefront)
storefront.wallet_method = lambda api,cid,value: owner_dashboard.choices(storefront,api,cid,value)

_previous_action = action
def action(a,c,x):
 if x == 'start':
  return storefront.start(a,c)
 return _previous_action(a,c,x)
handle_action = action

import payment_mode as _pm
_previous_action_stars=action
def action(a,c,x):
    if owner_stock.handle(storefront,a,c,x): return
    if x == 'admin': return storefront.home(a,c)
    if _pm.blocked_callback(x): return storefront._blocked_notice(a,c)
    if owner_dashboard.handle(storefront,a,c,x): return
    return _previous_action_stars(a,c,x)
handle_action=action

if __name__=='__main__':
 main()
