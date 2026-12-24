import pathlib,re,ast
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def repre(p,pat,new,name,flags=0):
 t=R(p)
 def repl(m): return re.sub(r'\\([1-9])',lambda g:m.group(int(g.group(1))) or '',new)
 t2,n=re.subn(pat,repl,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
def replace_fn(p,name,newsrc):
 src=R(p); tree=ast.parse(src)
 for n in tree.body:
  if isinstance(n,ast.FunctionDef) and n.name==name:
   lines=src.splitlines(True); W(p,''.join(lines[:n.lineno-1])+newsrc+''.join(lines[n.end_lineno:])); print('OK fn',name); return
 print('MISS fn',name)
# shop signature fix
repre('merchant_catalog.py',r'section\(api, cid, None, "all_products", page\)','section(api, cid, "all_products", page)','shop call')
# folders/aikeys rewrite with real APIs
replace_fn('merchant_catalog.py','folders','''def folders(api, cid):
    ar = s.lang(cid) == "ar"
    data = catalog(); ai = ai_catalog(); groups = display_groups(data, ai)
    rows = []
    for key in MINI_SECTION_ORDER:
        items = groups.get(key) or []
        if not items: continue
        default = MINI_SECTION_NAMES.get(key, key)
        label = s.ui_label(f"section:{key}", default)
        icon = s.ui_icon(f"section:{key}") or brand_icon(items[0])
        rows.append([s.btn(f"{label} ({len(items)})", f"merchant:section:{key}:0", icon=icon, style="primary")])
    rows.append([bl.nav_btn(s, cid, "nav_back", "merchant:shop"), bl.nav_btn(s, cid, "nav_main", "home")])
    s.send(api, cid, "Sections", rows)


''')
replace_fn('merchant_catalog.py','aikeys','''def aikeys(api, cid):
    return section(api, cid, "api_keys", 0)


''')
# section top rows, green products, counter, red nav
repre('merchant_catalog.py',r'(    rows = \[\]\n)(    for product in chunk:)','''\\1    if category == "all_products":
        rows.append([bl.nav_btn(s, cid, "nav_folders", "merchant:folders")])
        rows.append([bl.nav_btn(s, cid, "nav_search", "search"), bl.nav_btn(s, cid, "nav_available", "merchant:section:available:0")])
\\2''','section top')
repre('merchant_catalog.py',r'rows\.append\(\[s\.btn\(title, f"merchant:product:\{product\[.id.\]\}", icon=brand_icon\(product\), style="primary"\)\]\)','rows.append([bl.product_btn(s, cid, product["id"], s.ui_label(product["id"], title), f"merchant:product:{product[chr(39)+chr(105)+chr(100)+chr(39)]}", icon=brand_icon(product))])','section green')
repre('merchant_catalog.py',r'    nav = \[\].*?rows\.append\(nav\)\n','''    nav = []
    if page > 0: nav.append(bl.nav_btn(s, cid, "nav_prev", f"merchant:section:{category}:{page-1}"))
    nav.append(s.btn(f"{page+1}/{pages}", "noop", style="primary"))
    if page + 1 < pages: nav.append(bl.nav_btn(s, cid, "nav_next", f"merchant:section:{category}:{page+1}"))
    rows.append(nav)
''','counter',re.S)
repre('merchant_catalog.py',r'rows\.append\(\[s\.btn\([^\n]*"merchant:shop"[^\n]*s\.btn\([^\n]*"merchant:refresh[^\n]*\]\)','rows.append([bl.nav_btn(s, cid, "nav_back", "merchant:folders" if category not in ("all_products", "available") else "home"), bl.nav_btn(s, cid, "nav_main", "home")])','red nav')
# display_row green
repre('merchant_catalog.py',r'(def display_row.*?style=)"primary"','\\1"success"','display green',re.S)
# callbacks in install action
for cb,fn in [('merchant:folders','folders'),('merchant:aikeys','aikeys')]:
 if cb not in R('merchant_catalog.py'):
  repre('merchant_catalog.py',r'^(\s*)if value\.startswith\("merchant:section:"\):','\\1if value == "'+cb+'":\n\\1    '+fn+'(api, cid); return True\n\\1if value.startswith("merchant:section:"):','callback '+cb,re.M)
# pandora section names fix
t=R('pandora_home.py'); t=t.replace('MINI_SECTION_LABELS.get(k, (k, k))[0 if is_ar else 1]','MINI_SECTION_NAMES.get(k, k)').replace('MINI_SECTION_LABELS.get(k, (k, k))[0]','MINI_SECTION_NAMES.get(k, k)').replace('MINI_SECTION_LABELS.get(k, (k, k))[1]','MINI_SECTION_NAMES.get(k, k)')
W('pandora_home.py',t); print('pandora names fixed')
# test assertion update
t=R('test_button_layout.py'); t=t.replace('section(api, cid, None, "all_products", page)','section(api, cid, "all_products", page)')
W('test_button_layout.py',t)
print('done')
