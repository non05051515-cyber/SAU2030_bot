import pathlib, ast
p=pathlib.Path('pandora_home.py'); t=p.read_text()
t=t.replace(chr(0x1f511)+' ','')
lines=t.splitlines(True)
a=next(i for i,l in enumerate(lines) if 'def item_label' in l)
b=next(i for i,l in enumerate(lines) if 'def category_hidden' in l)
new='''    def item_label(cid, kind, item_id):
        ar = storefront.tr(cid, "ar", "en") == "ar"
        if kind == "navigation":
            v = __import__("button_layout").NAV_BUTTONS.get(item_id)
            return storefront.ui_label(item_id, v[0] if ar else v[1]) if v else item_id
        if kind == "sections":
            _mc = __import__("merchant_catalog")
            k = item_id.split(":", 1)[-1]
            d = _mc.AI_SECTIONS.get(k, (_mc.MINI_SECTION_NAMES.get(k, k), _mc.MINI_SECTION_NAMES.get(k, k)))
            return storefront.ui_label(item_id, d[0] if ar else d[1])
        if kind in ("home", "shop"):
            choices = HOME_BUTTONS if kind == "home" else SHOP_BUTTONS
            entry = next((x for x in choices if x[0] == item_id), None)
            if entry:
                return storefront.ui_label(item_id, storefront.tr(cid, entry[1], entry[2]))
            return item_id
        return category_label(cid, item_id)
'''
lines[a:b]=[new]; t=''.join(lines); print('item_label replaced')
t=t.replace('False if kind == "home"','False if kind in ("home", "navigation", "sections")')
lines=[l for l in t.splitlines(True) if 'ownerbuttons:list:navigation' not in l and 'ownerbuttons:list:sections' not in l]
for i,l in enumerate(lines):
    if 'def show_menu' in l: sm=i; break
for i in range(sm,len(lines)):
    if '"admin"' in lines[i] and 'btn' in lines[i]:
        ind=lines[i][:len(lines[i])-len(lines[i].lstrip())]
        lines[i]=ind+'[storefront.btn(storefront.tr(cid, "التنقل", "Navigation"), "ownerbuttons:list:navigation:0", style="primary")],\n'+ind+'[storefront.btn(storefront.tr(cid, "المجلدات", "Sections"), "ownerbuttons:list:sections:0", style="primary")],\n'+lines[i]
        print('menu rows before back',i+1); break
t=''.join(lines)
lines=t.splitlines(True)
for i,l in enumerate(lines):
    if 'ownerbuttons:name:' in l and 'btn' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'[storefront.btn(storefront.tr(cid, "تعديل الاسم", "Rename"), f"ownerbuttons:name:{kind}:{token}", style="primary")],\n'
    if 'ownerbuttons:icon:' in l and 'btn' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'[storefront.btn(storefront.tr(cid, "إضافة أيقونة", "Add icon"), f"ownerbuttons:icon:{kind}:{token}", style="primary")],\n'
t=''.join(lines); p.write_text(t)
try: ast.parse(t); print('pandora parse ok')
except Exception as e: print('pandora parse FAIL',e)
m=pathlib.Path('merchant_catalog.py'); mt=m.read_text()
mt=mt.replace('display_groups(data, ai)','display_groups()')
lines=mt.splitlines(True)
for i,l in enumerate(lines):
    if 'AI_SECTIONS =' in l or 'AI_SECTIONS=' in l:
        lines[i]=l.replace(chr(0x1f511)+' ','').replace(chr(0x1f916)+' ','')
    if 'default = MINI_SECTION_NAMES.get(key, key)' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'_d = AI_SECTIONS.get(key, (MINI_SECTION_NAMES.get(key, key), MINI_SECTION_NAMES.get(key, key)))\n'+ind+'default = _d[0] if ar else _d[1]\n'
    if 'label = s.ui_label(f"section:{key}", default)' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'label = __import__("animated_button_icons").clean_label(s.ui_label(f"section:{key}", default))\n'
mt=''.join(lines); m.write_text(mt)
try: ast.parse(mt); print('merchant parse ok')
except Exception as e: print('merchant parse FAIL',e)
for name,tt in [('pandora',t),('merchant',mt)]:
    ls=tt.splitlines()
    for i,l in enumerate(ls):
        if any(k in l for k in ['ownerbuttons:name"','ownerbuttons:icon"','home_ai_keys','def home_button','pending_name','pending_icon','ui_label_set','set_ui_label','category_icons']):
            print(name,i+1,l.strip()[:170])
