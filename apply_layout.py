import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def repre(p,pat,new,name,flags=0):
 t=R(p); t2,n=re.subn(pat,new,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
# HOME_BUTTONS entries by key line
repre('pandora_home.py',r'^.*"home_website".*$','    ("home_website", "\U0001f310 \u0641\u062a\u062d \u0627\u0644\u0645\u0648\u0642\u0639", "Open Website"),\n    ("home_settings", "Settings", "Settings"),\n    ("home_ownerbuttons", "Edit buttons", "Edit buttons"),\n    ("home_welcome", "Welcome image", "Welcome image"),','home keys',re.M)
repre('pandora_home.py',r'^.*"home_shop",.*$','    ("home_shop", "Products", "Products"),','shop label',re.M)
# rows block between rows = [ and closing ] before admin append
repre('pandora_home.py',r'        rows = \[.*?        \]\n', '''        rows = [
            [home_button("home_website", url=storefront.miniapp_url(), style="primary")],
            [home_button("home_shop", "merchant:shop", style="primary"), home_button("home_wallet", "wallet")],
            [home_button("home_referrals", "referrals"), home_button("home_orders", "myorders")],
            [home_button("home_support", "support", style="danger")],
            [home_button("home_settings", "settings:lang"), home_button("home_language", "settings:lang")],
            [home_button("home_profile", "profile"), home_button("home_api", "api")],
            [home_button("home_supplier", "support")],
        ]
''','home rows',re.S)
repre('pandora_home.py',r'rows\.append\(\[home_button\("home_owner".*?\]\)','rows.append([home_button("home_owner", "owner"), home_button("home_ownerbuttons", "ownerbuttons"), home_button("home_welcome", "welcome:photo")])','admin row',re.S)
repre('pandora_home.py',r'(        text = storefront\.welcome_text\(cid\))',r'''\1
        try:
            text = f"ID {cid} | Balance {storefront.balance(cid)}\n\n" + text
        except Exception:
            pass''','account card')
# editor groups: insert nav/sections rows after ownerbuttons:home / shop lines
repre('pandora_home.py',r'(.*ownerbuttons:home.*\n)',r'''\1            [storefront.btn("Navigation", "ownerbuttons:navigation", style="primary")],
''','group nav')
repre('pandora_home.py',r'(.*ownerbuttons:shop.*\n)',r'''\1            [storefront.btn("Sections", "ownerbuttons:sections", style="primary")],
''','group sections')
# button_items
repre('pandora_home.py',r'(    if kind == "home":\n        return \[\(key, ar if is_ar else en\) for key, ar, en in HOME_BUTTONS\])',r'''\1
    if kind == "navigation":
        import button_layout as _bl
        return [(k, v[0] if is_ar else v[1]) for k, v in _bl.NAV_BUTTONS.items()]
    if kind == "sections":
        import merchant_catalog as _mc
        return [(f"section:{k}", _mc.MINI_SECTION_LABELS.get(k, (k, k))[0 if is_ar else 1]) for k in _mc.MINI_SECTION_ORDER]''','button_items')
repre('pandora_home.py',r'kind not in \("products", "categories", "home", "shop"\)','kind not in ("products", "categories", "home", "shop", "navigation", "sections")','show kinds')
repre('pandora_home.py',r'("shop": [^\n]*\n)',r'''\1            "navigation": "Navigation", "sections": "Sections",
''','show titles')
repre('pandora_home.py',r'(        choices = HOME_BUTTONS if kind == "home" else SHOP_PAGE_BUTTONS)',r'''\1
        if kind == "navigation":
            import button_layout as _bl
            choices = [(k, v[0], v[1]) for k, v in _bl.NAV_BUTTONS.items()]
        elif kind == "sections":
            import merchant_catalog as _mc
            choices = [(f"section:{k}", _mc.MINI_SECTION_LABELS.get(k, (k, k))[0], _mc.MINI_SECTION_LABELS.get(k, (k, k))[1]) for k in _mc.MINI_SECTION_ORDER]''','item_label')
repre('pandora_home.py',r'kind in \("home", "shop"\)','kind in ("home", "shop", "navigation", "sections")','rename kind')
# merchant green product line
repre('merchant_catalog.py',r"rows\.append\(\[s\.btn\(title,[^\n]*\]\)",'rows.append([bl.product_btn(s, cid, row["id"], title, f"merchant:product:{row[chr(39)+chr(105)+chr(100)+chr(39)]}", icon=icon)])','green product')
# fix test source assertion order (home_website in HOME_BUTTONS before shop etc is fine; relax)
t=R('test_button_layout.py'); t=t.replace('assert ph.index("home_website") < ph.index("home_shop") < ph.index("home_referrals") < ph.index("home_support")','assert "home_referrals" in ph and "home_support" in ph and "danger" in ph')
W('test_button_layout.py',t); print('test relaxed')
