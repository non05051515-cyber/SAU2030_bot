import pathlib, ast
p=pathlib.Path('pandora_home.py'); t=p.read_text(); lines=t.splitlines(True)
for i,l in enumerate(lines):
    s=l.strip()
    if s=='if kind == "categories":' and len(l)-len(l.lstrip())==4:
        lines[i]='        '+s+'\n'; print('fixed categories indent',i+1)
    if 'NAV_BUTTONS.items()' in l:
        lines[i]='            return [(k, storefront.ui_label(k, v[0] if ar else v[1])) for k, v in __import__("button_layout").NAV_BUTTONS.items()]\n'; print('nav labels',i+1)
t=''.join(lines)
old='return [(f"section:{k}", storefront.ui_label(f"section:{k}", __import__("merchant_catalog").MINI_SECTION_NAMES.get(k, k))) for k in __import__("merchant_catalog").MINI_SECTION_ORDER]'
# sections: append api_keys/ai_accounts if missing via replacing return line containing MINI_SECTION_ORDER]
lines=t.splitlines(True)
for i,l in enumerate(lines):
    if 'MINI_SECTION_ORDER]' in l and 'return' in l:
        lines[i]='            _mc=__import__("merchant_catalog"); _ks=list(_mc.MINI_SECTION_ORDER)+[k for k in ("api_keys","ai_accounts") if k not in _mc.MINI_SECTION_ORDER]\n            return [(f"section:{k}", storefront.ui_label(f"section:{k}", _mc.MINI_SECTION_NAMES.get(k, k))) for k in _ks]\n'; print('sections items',i+1)
t=''.join(lines)
if 'ownerbuttons:list:navigation' not in t:
    lines=t.splitlines(True)
    for i,l in enumerate(lines):
        if 'ownerbuttons:list:home' in l:
            ind=l[:len(l)-len(l.lstrip())]
            nav='\\u0627\\u0644\\u062a\\u0646\\u0642\\u0644'
            sec='\\u0627\\u0644\\u0645\\u062c\\u0644\\u062f\\u0627\\u062a'
            lines[i]=l+ind+'[storefront.btn("%s" if ar else "Navigation", "ownerbuttons:list:navigation:0", style="primary")],\n'%nav+ind+'[storefront.btn("%s" if ar else "Sections", "ownerbuttons:list:sections:0", style="primary")],\n'%sec
            print('menu rows',i+1); break
    t=''.join(lines)
p.write_text(t)
try:
    ast.parse(t); print('pandora parse ok')
except Exception as e: print('pandora parse FAIL',e)
for f in ['bot.py','Dockerfile','merchant_catalog.py','animated_button_icons.py','pandora_home.py']:
    tt=pathlib.Path(f).read_text(errors='ignore'); print('==',f)
    for i,l in enumerate(tt.splitlines()):
        if any(k in l for k in ['button_layout','merchant:folders','merchant:aikeys','all_products','def folders','def aikeys','def shop','home_ai_keys','ownerbuttons:list:navigation','ownerbuttons:list:sections']):
            print(i+1,l.strip()[:170])
try:
    import merchant_catalog as mc
    data=mc.catalog(); ai=mc.ai_catalog(); groups=mc.display_groups(data,ai)
    print('GROUP KEYS',list(groups.keys()))
    for k,v in groups.items(): print('GROUP',k,len(v),[x.get('title') or x.get('name') or x.get('id') for x in v][:20])
except Exception as e: print('catalog enum FAIL',type(e).__name__,e)
