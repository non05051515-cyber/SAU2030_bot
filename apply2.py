import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def repre(p,pat,new,name,flags=0):
 t=R(p)
 def repl(m): return re.sub(r'\\([1-9])',lambda g:m.group(int(g.group(1))) or '',new)
 t2,n=re.subn(pat,repl,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
repre('animated_button_icons.py',r'^.*result = dict\(button.*$','    result = dict(button, text=clean_label(button["text"]) or button["text"], icon_custom_emoji_id=icon_id)','strip fallback',re.M)
print([l for l in R('animated_button_icons.py').splitlines() if 'result' in l])
repre('pandora_home.py',r'(.*"home_shop".*\n)','\\1    ("home_ai_keys", "\\U0001f511 \\u0645\\u0641\\u0627\\u062a\\u064a\\u062d AI", "AI Keys"),\n','ai keys key')
repre('pandora_home.py',r'(.*home_shop.*merchant:shop.*\n)','\\1            [home_button(storefront, cid, "home_ai_keys", "merchant:aikeys", style="primary")],\n','ai keys row')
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
repre('merchant_catalog.py',r'(        elif data == "merchant:folders":)','        elif data == "merchant:aikeys":\n            return aikeys(api, cid, mid)\n\\1','aikeys callback')
print('done2')
