import pathlib,re,ast
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def rep(p,old,new,name):
 t=R(p); print(('OK ' if old in t else 'MISS ')+p+' '+name)
 if old in t: W(p,t.replace(old,new,1))
def repre(p,pat,new,name,flags=0):
 t=R(p); t2,n=re.subn(pat,new,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
def replace_fn(p,name,newsrc):
 src=R(p); tree=ast.parse(src)
 for n in tree.body:
  if isinstance(n,ast.FunctionDef) and n.name==name:
   lines=src.splitlines(True); W(p,''.join(lines[:n.lineno-1])+newsrc+''.join(lines[n.end_lineno:])); print('OK fn',p,name); return
 print('MISS fn',p,name)

# merchant
rep('merchant_catalog.py','import storefront as s','import storefront as s\nimport button_layout as bl','import bl')
replace_fn('merchant_catalog.py','shop','def shop(api, cid, page=0):\n    return section(api, cid, None, "all_products", page)\n\n\n')
replace_fn('merchant_catalog.py','folders','''def folders(api, cid, mid=None):
    ar = s.lang(cid) == "ar"
    groups = {}
    for p in central_products():
        groups.setdefault(section_key(p), []).append(p)
    rows = []
    for key in MINI_SECTION_ORDER:
        items = groups.get(key) or []
        if not items: continue
        default = MINI_SECTION_LABELS.get(key, (key, key))[0 if ar else 1]
        label = s.ui_label(f"section:{key}", default)
        icon = s.ui_icon(f"section:{key}") or brand_icon(items[0])
        rows.append([s.btn(f"{label} ({len(items)})", f"merchant:section:{key}:0", icon=icon, style="primary")])
    rows.append([bl.nav_btn(s, cid, "nav_back", "shop"), bl.nav_btn(s, cid, "nav_main", "home")])
    text = "📁 الأقسام" if ar else "📁 Sections"
    return s.edit_or_send(api, cid, mid, text, rows)


''')
# section top rows + green rename + pagination counter + red nav
rep('merchant_catalog.py','    rows = []\n    for row in chunk:','''    rows = []
    if category in ("all_products", "available"):
        rows.append([bl.nav_btn(s, cid, "nav_folders", "merchant:folders")])
        rows.append([bl.nav_btn(s, cid, "nav_search", "merchant:search"), bl.nav_btn(s, cid, "nav_available", "merchant:section:available:0")])
    for row in chunk:''','section top rows')
repre('merchant_catalog.py',r"rows\.append\(\[s\.btn\(title, f\"merchant:product:\{row\['id'\]\}\"[^]]*\)\]\)",'rows.append([bl.product_btn(s, cid, row["id"], s.ui_label(row["id"], title), f"merchant:product:{row[chr(39)+chr(105)+chr(100)+chr(39)]}", icon=icon)])','section green product')
repre('merchant_catalog.py',r"nav = \[\].*?rows\.append\(\[s\.btn\(back[^]]*\)\]\)",'''nav = []
    if page > 0: nav.append(bl.nav_btn(s, cid, "nav_prev", f"merchant:section:{category}:{page-1}"))
    nav.append(s.btn(f"{page+1}/{pages}", "noop", style="primary"))
    if page + 1 < pages: nav.append(bl.nav_btn(s, cid, "nav_next", f"merchant:section:{category}:{page+1}"))
    rows.append(nav)
    back_target = "home" if category in ("all_products", "available") else "merchant:folders"
    rows.append([bl.nav_btn(s, cid, "nav_back", back_target), bl.nav_btn(s, cid, "nav_main", "home")])''','section pagination nav',flags=re.S)
rep('merchant_catalog.py','        elif data.startswith("merchant:section:"):','        elif data == "merchant:folders":\n            return folders(api, cid, mid)\n        elif data.startswith("merchant:section:"):','folders callback')

# pandora home
rep('pandora_home.py','"home_website": ("🌐 الموقع", "🌐 Website"),','"home_website": ("🌐 فتح الموقع", "🌐 Open website"),\n    "home_ownerbuttons": ("🎛 تعديل الأزرار", "🎛 Edit buttons"),\n    "home_welcome": ("🖼 تغيير صورة الترحيب", "🖼 Welcome image"),','home keys')
old_rows='''        rows = [
            [website],
            [home_button("home_shop", "shop", style="primary"), home_button("home_wallet", "wallet")],
            [home_button("home_orders", "orders"), home_button("home_profile", "profile")],
            [home_button("home_referrals", "referrals")],
            [home_button("home_api", "api")],
            [home_button("home_support", "support")],
            [home_button("home_language", "language"), home_button("home_settings", "settings")],
            [home_button("home_supplier", "support")],
        ]'''
new_rows='''        rows = [
            [website],
            [home_button("home_shop", "shop", style="primary"), home_button("home_wallet", "wallet")],
            [home_button("home_referrals", "referrals"), home_button("home_orders", "orders")],
            [home_button("home_support", "support", style="danger")],
            [home_button("home_settings", "settings"), home_button("home_language", "language")],
            [home_button("home_profile", "profile"), home_button("home_api", "api")],
            [home_button("home_supplier", "support")],
        ]'''
rep('pandora_home.py',old_rows,new_rows,'home rows')
repre('pandora_home.py',r"rows\.append\(\[home_button\(\"home_owner\".*?\]\)",'rows.append([home_button("home_owner", "owner"), home_button("home_ownerbuttons", "ownerbuttons"), home_button("home_welcome", "ownerwelcome")])','admin row')
rep('pandora_home.py','        text = storefront.welcome_text(cid)','''        text = storefront.welcome_text(cid)
        try:
            _bal = storefront.balance(cid)
            text = f"👤 {cid}\\n💰 {_bal}\\n\\n" + text
        except Exception:
            pass''','account card')
# editor groups labels + navigation/sections
rep('pandora_home.py','"🏠 أزرار الرئيسية"','"🏠 الرئيسية"','group home')
rep('pandora_home.py','"📂 تصنيفات المنتجات"','"📁 الأقسام"','group sections')
rep('pandora_home.py','"🛍 منتجات"','"🛍 المنتجات"','group products')
repre('pandora_home.py',r"(\[storefront\.btn\(\"🏠 الرئيسية\".*?\],\n)",r"\1            [storefront.btn('🧭 التنقل' if ar else '🧭 Navigation', 'ownerbuttons:navigation', style='primary')],\n            [storefront.btn('📁 أقسام المتجر' if ar else '📁 Store sections', 'ownerbuttons:sections', style='primary')],\n",'editor nav groups')
print('editor contexts')
for m in re.finditer(r'.{0,80}kind.{0,120}',R('pandora_home.py')): print(m.group(0).replace(chr(10),' '))
print('buy contexts')
for f in ['product_details.py','storefront.py','merchant_catalog.py']:
 for i,l in enumerate(R(f).splitlines(),1):
  if 'شراء' in l or 'nav_buy' in l: print(f,i,l.strip()[:200])
