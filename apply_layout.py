import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def repre(p,pat,new,name,flags=0):
 t=R(p); t2,n=re.subn(pat,new,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
AR=lambda s: s.encode().decode('unicode_escape') if False else s
# Arabic labels via unicode escapes in generated code
labels={'home_settings':'\\u2699\\ufe0f \\u0627\\u0644\\u0625\\u0639\\u062f\\u0627\\u062f\\u0627\\u062a','home_ownerbuttons':'\\U0001f39b \\u062a\\u0639\\u062f\\u064a\\u0644 \\u0627\\u0644\\u0623\\u0632\\u0631\\u0627\\u0631','home_welcome':'\\U0001f5bc \\u062a\\u063a\\u064a\\u064a\\u0631 \\u0635\\u0648\\u0631\\u0629 \\u0627\\u0644\\u062a\\u0631\\u062d\\u064a\\u0628','home_shop':'\\U0001f6cd \\u0627\\u0644\\u0645\\u0646\\u062a\\u062c\\u0627\\u062a'}
for k,v in labels.items():
 repre('pandora_home.py',r'^(.*"'+k+r'", )"[^"]*"',r'\g<1>"'+v+'"','label '+k,re.M)
# fix rows home_button signature
repre('pandora_home.py',r'        rows = \[.*?        \]\n','''        rows = [
            [home_button(storefront, cid, "home_website", url=storefront.miniapp_url(), style="primary")],
            [home_button(storefront, cid, "home_shop", "merchant:shop", style="primary"), home_button(storefront, cid, "home_wallet", "wallet")],
            [home_button(storefront, cid, "home_referrals", "referrals"), home_button(storefront, cid, "home_orders", "myorders")],
            [home_button(storefront, cid, "home_support", "support", style="danger")],
            [home_button(storefront, cid, "home_settings", "settings:lang"), home_button(storefront, cid, "home_language", "settings:lang")],
            [home_button(storefront, cid, "home_profile", "profile"), home_button(storefront, cid, "home_api", "api")],
            [home_button(storefront, cid, "home_supplier", "support")],
        ]
''','home rows fix',re.S)
repre('pandora_home.py',r'rows\.append\(\[home_button\("home_owner".*?\]\)','rows.append([home_button(storefront, cid, "home_owner", "owner"), home_button(storefront, cid, "home_ownerbuttons", "ownerbuttons"), home_button(storefront, cid, "home_welcome", "welcome:photo")])','admin row fix',re.S)
# title dict fix
repre('pandora_home.py',r'        title = \{.*?        \}\n','''        title = {
            "products": "Products", "categories": "Categories",
            "home": "Home", "shop": "Products",
            "navigation": "Navigation", "sections": "Sections",
        }
''','title dict',re.S)
# remove duplicate item_label inserted block (second occurrence) - keep first, delete duplicate exact block if twice
t=R('pandora_home.py')
blk='''        if kind == "navigation":
            import button_layout as _bl
            choices = [(k, v[0], v[1]) for k, v in _bl.NAV_BUTTONS.items()]
        elif kind == "sections":
            import merchant_catalog as _mc
            choices = [(f"section:{k}", _mc.MINI_SECTION_LABELS.get(k, (k, k))[0], _mc.MINI_SECTION_LABELS.get(k, (k, k))[1]) for k in _mc.MINI_SECTION_ORDER]
'''
if t.count(blk)>1:
 t=t.replace(blk,'',1); W('pandora_home.py',t); print('dedup item_label')
# show_menu groups: add navigation/sections rows before closing ] of rows in show_menu
repre('pandora_home.py',r'(ownerbuttons:list:categories:0.*?\n)(        \])',r'''\1            [storefront.btn("Navigation", "ownerbuttons:list:navigation:0", style="primary"), storefront.btn("Sections", "ownerbuttons:list:sections:0", style="primary")],
\2''','menu groups',re.S)
# button_items add nav/sections after home branch
repre('pandora_home.py',r'(    if kind == "home":\n        return \[.*HOME_BUTTONS.*\]\n)',r'''\1    if kind == "navigation":
        import button_layout as _bl
        return [(k, v[0] if is_ar else v[1]) for k, v in _bl.NAV_BUTTONS.items()]
    if kind == "sections":
        import merchant_catalog as _mc
        return [(f"section:{k}", _mc.MINI_SECTION_LABELS.get(k, (k, k))[0 if is_ar else 1]) for k in _mc.MINI_SECTION_ORDER]
''','button_items')
# detail hide only products/categories/shop
repre('pandora_home.py',r'if kind != "home":','if kind not in ("home", "navigation", "sections"):','detail hide')
print('done')
