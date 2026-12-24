import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def rep(p,old,new,name):
 t=R(p); print(('OK ' if old in t else 'MISS ')+p+' '+name)
 if old in t: W(p,t.replace(old,new,1))
def repre(p,pat,new,name,flags=0):
 t=R(p); t2,n=re.subn(pat,new,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
for cb in ['settings','merchant:search','faq','terms','balance']:
 print(cb, R('storefront.py').count(cb), R('merchant_catalog.py').count(cb))
# pandora labels/keys
rep('pandora_home.py','("home_website", "🌐 زيارة الموقع", "🌐 Visit Website")','("home_website", "🌐 فتح الموقع", "🌐 Open Website"),\n    ("home_settings", "⚙️ الإعدادات", "⚙️ Settings"),\n    ("home_ownerbuttons", "🎛 تعديل الأزرار", "🎛 Edit buttons"),\n    ("home_welcome", "🖼 تغيير صورة الترحيب", "🖼 Welcome image")','home keys')
rep('pandora_home.py','("home_shop", "🛍 تسوق الآن", "🛍 Shop Now")','("home_shop", "🛍 المنتجات", "🛍 Products")','products label')
rep('pandora_home.py','("home_owner", "👑 لوحة المالك", "👑 Owner Panel")','("home_owner", "👑 لوحة المالك", "👑 Owner Panel")','owner label')
old='''        rows = [
            [home_button("home_website", url=storefront.miniapp_url(), style="primary")],
            [home_button("home_shop", "merchant:shop", style="primary"),
             home_button("home_orders", "myorders")],
            [home_button("home_wallet", "wallet"),
             home_button("home_profile", "profile")],
            [home_button("home_referrals", "referrals")],
            [home_button("home_api", "api")],
            [home_button("home_support", "support")],
            [home_button("home_language", "settings:lang")],
            [home_button("home_supplier", "support")],
        ]'''
new='''        rows = [
            [home_button("home_website", url=storefront.miniapp_url(), style="primary")],
            [home_button("home_shop", "merchant:shop", style="primary"),
             home_button("home_wallet", "wallet")],
            [home_button("home_referrals", "referrals"),
             home_button("home_orders", "myorders")],
            [home_button("home_support", "support", style="danger")],
            [home_button("home_settings", "settings:lang"),
             home_button("home_language", "settings:lang")],
            [home_button("home_profile", "profile"),
             home_button("home_api", "api")],
            [home_button("home_supplier", "support")],
        ]'''
rep('pandora_home.py',old,new,'home rows')
repre('pandora_home.py',r'rows\.append\(\[home_button\("home_owner".*?\]\)','rows.append([home_button("home_owner", "owner"), home_button("home_ownerbuttons", "ownerbuttons"), home_button("home_welcome", "welcome:photo")])','admin row',flags=re.S)
rep('pandora_home.py','        text = storefront.welcome_text(cid)','''        text = storefront.welcome_text(cid)
        try:
            text = f"👤 {cid}\\n💰 {storefront.balance(cid)}\\n\\n" + text
        except Exception:
            pass''','account card')
# editor groups
rep('pandora_home.py','[storefront.btn("🏠 أزرار الرئيسية" if ar else "🏠 Home buttons", "ownerbuttons:home", style="primary")]','[storefront.btn("🏠 الرئيسية" if ar else "🏠 Home", "ownerbuttons:home", style="primary"), storefront.btn("🧭 التنقل" if ar else "🧭 Navigation", "ownerbuttons:navigation", style="primary")]','group home nav')
rep('pandora_home.py','[storefront.btn("🛍 أزرار صفحة المنتجات" if ar else "🛍 Shop page buttons", "ownerbuttons:shop", style="primary")]','[storefront.btn("🛍 المنتجات" if ar else "🛍 Products", "ownerbuttons:shop", style="primary"), storefront.btn("📁 الأقسام" if ar else "📁 Sections", "ownerbuttons:sections", style="primary")]','group products sections')
rep('pandora_home.py','[storefront.btn("📂 تصنيفات المنتجات" if ar else "📂 Product categories", "ownerbuttons:categories", style="primary")]','[storefront.btn("📂 تصنيفات" if ar else "📂 Categories", "ownerbuttons:categories", style="primary")]','group categories')
# editor kinds navigation/sections
rep('pandora_home.py','    if kind == "home":\n        return [(key, ar if is_ar else en) for key, ar, en in HOME_BUTTONS]','''    if kind == "home":
        return [(key, ar if is_ar else en) for key, ar, en in HOME_BUTTONS]
    if kind == "navigation":
        import button_layout as _bl
        return [(k, v[0] if is_ar else v[1]) for k, v in _bl.NAV_BUTTONS.items()]
    if kind == "sections":
        import merchant_catalog as _mc
        return [(f"section:{k}", _mc.MINI_SECTION_LABELS.get(k, (k, k))[0 if is_ar else 1]) for k in _mc.MINI_SECTION_ORDER]''','button_items nav sections')
rep('pandora_home.py','if kind not in ("products", "categories", "home", "shop"):','if kind not in ("products", "categories", "home", "shop", "navigation", "sections"):','show_list kinds')
rep('pandora_home.py','"shop": "🛍 أزرار صفحة المنتجات" if ar else "🛍 Shop page buttons",','"shop": "🛍 المنتجات" if ar else "🛍 Products", "navigation": "🧭 التنقل" if ar else "🧭 Navigation", "sections": "📁 الأقسام" if ar else "📁 Sections",','show_list titles')
rep('pandora_home.py','choices = HOME_BUTTONS if kind == "home" else SHOP_PAGE_BUTTONS','''choices = HOME_BUTTONS if kind == "home" else SHOP_PAGE_BUTTONS
        if kind == "navigation":
            import button_layout as _bl
            choices = [(k, v[0], v[1]) for k, v in _bl.NAV_BUTTONS.items()]
        elif kind == "sections":
            import merchant_catalog as _mc
            choices = [(f"section:{k}", _mc.MINI_SECTION_LABELS.get(k, (k, k))[0], _mc.MINI_SECTION_LABELS.get(k, (k, k))[1]) for k in _mc.MINI_SECTION_ORDER]''','item_label nav sections')
rep('pandora_home.py','if kind in ("home", "shop"):','if kind in ("home", "shop", "navigation", "sections"):','rename save kind')
rep('pandora_home.py','✏️ تغيير الاسم','✏️ تعديل الاسم','rename label')
rep('pandora_home.py','🎞 تغيير الأيقونة المتحركة','🎞 إضافة أيقونة','icon label')
# merchant green product (fix pattern) + buy editable
repre('merchant_catalog.py',r"rows\.append\(\[s\.btn\(title,[^\n]*\]\)",'rows.append([bl.product_btn(s, cid, row["id"], title, f"merchant:product:{row[chr(39)+chr(105)+chr(100)+chr(39)]}", icon=icon)])','section green product')
for f in ['storefront.py','product_details.py']:
 t=R(f); t2,n=re.subn(r"btn\(tr\(cid, '🛒 شراء الآن'", "btn(ui_label('nav_buy', tr(cid, '🛒 شراء الآن'", t)
 # close ui_label paren before , 'buy:'
 t2=re.sub(r"(btn\(ui_label\('nav_buy', tr\(cid,[^)]*\))", r"\1)", t2)
 print(f,'buy label',n)
 if n: W(f,t2)
# tests
pathlib.Path('test_button_layout.py').write_text('''import sqlite3, button_layout as bl\nclass Fake:\n    UI_ICON_LABELS={}\n    def __init__(self): self.labels={"nav_back":"رجوع مخصص"}; self.icons={"nav_back":"123","p1":"456"}\n    def lang(self,cid): return "ar"\n    def ui_label(self,k,d): return self.labels.get(k,d)\n    def ui_icon(self,k): return self.icons.get(k)\n    def btn(self,label,action=None,icon=None,style=None,url=None,web_app=None):\n        b={"text":label,"callback_data":action,"style":style}\n        if icon: b["icon_custom_emoji_id"]=icon\n        return b\ndef test_navigation_payload():\n    s=Fake(); b=bl.nav_btn(s,1,"nav_back","home")\n    assert b=={"text":"رجوع مخصص","callback_data":"home","style":"danger","icon_custom_emoji_id":"123"}\n    assert bl.nav_btn(s,1,"nav_main","home")["style"]=="danger"\n    assert bl.nav_btn(s,1,"nav_next","x")["text"]=="التالي"\n    assert bl.nav_btn(s,1,"nav_buy","buy:1")["style"]=="success"\n    assert bl.nav_btn(s,1,"nav_folders","merchant:folders")["text"]=="عرض بالمجلدات"\ndef test_product_payload():\n    s=Fake(); b=bl.product_btn(s,1,"p1","ChatGPT","merchant:product:p1")\n    assert b["style"]=="success" and b["icon_custom_emoji_id"]=="456" and b["callback_data"]=="merchant:product:p1"\ndef test_reset_once_keeps_products(tmp_path):\n    db=tmp_path/"t.db"; c=sqlite3.connect(db)\n    c.executescript("CREATE TABLE ui_button_labels(k TEXT,v TEXT);CREATE TABLE category_icons(k TEXT,v TEXT);CREATE TABLE products(id TEXT,price INT);INSERT INTO ui_button_labels VALUES('a','b');INSERT INTO category_icons VALUES('a','1');INSERT INTO products VALUES('p',10);"); c.commit(); c.close()\n    class S:\n        def db(self): return sqlite3.connect(db)\n    assert bl.reset_overrides_once(S()) is True\n    assert bl.reset_overrides_once(S()) is False\n    c=sqlite3.connect(db)\n    assert c.execute("SELECT COUNT(*) FROM ui_button_labels").fetchone()[0]==0\n    assert c.execute("SELECT COUNT(*) FROM category_icons").fetchone()[0]==0\n    assert c.execute("SELECT price FROM products").fetchone()[0]==10\ndef test_source_layout():\n    mc=open("merchant_catalog.py").read(); ph=open("pandora_home.py").read()\n    assert 'section(api, cid, None, "all_products", page)' in mc\n    assert "merchant:folders" in mc and "nav_folders" in mc and "{page+1}/{pages}" in mc\n    assert "nav_back" in mc and "nav_main" in mc\n    assert ph.index("home_website") < ph.index("home_shop") < ph.index("home_referrals") < ph.index("home_support")\n    assert "ownerbuttons:navigation" in ph and "ownerbuttons:sections" in ph\n''')
print('tests written')
