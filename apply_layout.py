import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
def repre(p,pat,new,name,flags=0):
 t=R(p)
 def repl(m): return re.sub(r'\\([1-9])',lambda g:m.group(int(g.group(1))) or '',new)
 t2,n=re.subn(pat,repl,t,count=1,flags=flags); print(('OK ' if n else 'MISS ')+p+' '+name)
 if n: W(p,t2)
# title dict stray line
repre('pandora_home.py',r'^.*"navigation": "Navigation", "sections": "Sections",\n.*title = \{.*\}\n','        title = {"products":"Products","categories":"Categories","home":"Home","shop":"Products","navigation":"Navigation","sections":"Sections"}\n','title fix',re.M)
# dedup home_ai_keys entries (keep first)
lines=R('pandora_home.py').splitlines(True); seen=False; out=[]
for l in lines:
 if '"home_ai_keys"' in l and 'home_button' not in l:
  if seen: continue
  seen=True
 out.append(l)
W('pandora_home.py',''.join(out)); print('dedup ai keys')
# admin row whole line
repre('pandora_home.py',r'^.*rows\.append.*home_owner.*$','            rows.append([home_button(storefront, cid, "home_owner", "admin"), home_button(storefront, cid, "home_ownerbuttons", "ownerbuttons"), home_button(storefront, cid, "home_welcome", "welcome:photo")])','admin row',re.M)
# button_items insert before categories
repre('pandora_home.py',r'(    if kind == "categories":)','''    if kind == "navigation":
        import button_layout as _bl
        return [(k, v[0] if is_ar else v[1]) for k, v in _bl.NAV_BUTTONS.items()]
    if kind == "sections":
        import merchant_catalog as _mc
        return [(f"section:{k}", _mc.MINI_SECTION_LABELS.get(k, (k, k))[0 if is_ar else 1]) for k in _mc.MINI_SECTION_ORDER]
\\1''','button_items')
# merchant callbacks folders/aikeys: insert before merchant:section branch any indent
for cb,fn in [('merchant:folders','folders'),('merchant:aikeys','aikeys')]:
 if cb not in R('merchant_catalog.py'):
  repre('merchant_catalog.py',r'^(\s*)(elif data\.startswith\("merchant:section:")','\\1elif data == "'+cb+'":\n\\1    return '+fn+'(api, cid, mid)\n\\1\\2','callback '+cb,re.M)
print('merchant callbacks', [l.strip()[:160] for l in R('merchant_catalog.py').splitlines() if 'merchant:' in l and 'data' in l])
print('section top', 'nav_folders' in R('merchant_catalog.py'), 'nav_back' in R('merchant_catalog.py'))
