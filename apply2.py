import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def repre(p,pat,new,name,flags=0):
 t=R(p); t2,n=re.subn(pat,new,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
# 1 animated icon only: always clean fallback emoji from text
repre('animated_button_icons.py',r"result = dict\(button, text=button\['text'\] if first in BRAND_EMOJIS else clean_label\(button\['text'\]\),",'result = dict(button, text=clean_label(button["text"]) or button["text"],','strip fallback')
# update its test expectations containing fallback retention
t=R('test_animated_button_icons.py'); print('animated test lines', [l for l in t.splitlines() if 'text' in l][:20])
# 2 AI keys home button (editable via HOME_BUTTONS)
repre('pandora_home.py',r'(.*"home_shop".*\n)',r'''\1    ("home_ai_keys", "\\U0001f511 \\u0645\\u0641\\u0627\\u062a\\u064a\\u062d AI", "AI Keys"),
''','ai keys key')
repre('pandora_home.py',r'(.*home_shop.*merchant:shop.*\n)',r'''\1            [home_button(storefront, cid, "home_ai_keys", "merchant:aikeys", style="primary")],
''','ai keys row')
# merchant aikeys screen + callback
if 'def aikeys(' not in R('merchant_catalog.py'):
 repre('merchant_catalog.py',r'(def folders\()','''def aikeys(api, cid, mid=None):
    ar = s.lang(cid) == "ar"
    keys = ("claude", "codex", "capcut", "key", "api")
    rows = []
    for p in central_products():
        hay = f"{p.get('id','')} {p.get('name_ar','')} {p.get('name_en','')} {p.get('category','')}".lower()
        if not any(k in hay for k in keys): continue
        title = product_label(p, s.lang(cid))
        label = s.ui_label(p["id"], title)
        prefix = "\\u0645\\u0641\\u062a\\u0627\\u062d " if ar else "Key: "
        if "key" not in label.lower() and prefix.strip() not in label: label = prefix + label
        rows.append([bl.product_btn(s, cid, p["id"], label, f"merchant:product:{p['id']}", icon=brand_icon(p))])
    rows.append([bl.nav_btn(s, cid, "nav_back", "home"), bl.nav_btn(s, cid, "nav_main", "home")])
    text = "\\U0001f511 \\u0645\\u0641\\u0627\\u062a\\u064a\\u062d AI" if ar else "AI Keys"
    return s.edit_or_send(api, cid, mid, text, rows)


\\1''','aikeys fn')
repre('merchant_catalog.py',r'(        elif data == "merchant:folders":)','''        elif data == "merchant:aikeys":
            return aikeys(api, cid, mid)
\\1''','aikeys callback')
print('done2')
