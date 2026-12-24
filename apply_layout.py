import pathlib, ast, re
m=pathlib.Path('merchant_catalog.py'); mt=m.read_text(); lines=mt.splitlines(True)
for i,l in enumerate(lines):
    if 'page = max(0, min(page,' in l and 'pages' not in ''.join(lines[i:i+3]):
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'pages = max(1, (len(candidates) + PAGE_SIZE - 1) // PAGE_SIZE)\n'+l; print('pages fix',i+1)
    if 'rows.append([s.btn(s.tr(cid,' in l and 'merchant:shop' in l:
        ind=l[:len(l)-len(l.lstrip())]
        lines[i]=ind+'_back = "home" if category in ("all_products", "available") else "merchant:folders"\n'+ind+'rows.append([bl.nav_btn(s, cid, "nav_back", _back), bl.nav_btn(s, cid, "nav_main", "home")])\n'+ind+'rows.append([bl.nav_btn(s, cid, "nav_refresh", f"merchant:section:{category}:{page}")])\n'
        print('bottom nav',i+1)
        if i+1<len(lines) and 'merchant:refresh' in lines[i+1]: lines[i+1]=''
mt=''.join(lines)
mt=mt.replace('style="success", icon=s.ui_icon(f"section:{key}")','style="primary", icon=s.ui_icon(f"section:{key}")')
mt=mt.replace('s.send(api, cid, "Sections", rows)','s.send(api, cid, s.tr(cid, "الأقسام", "Sections"), s.kb(rows))')
m.write_text(mt); ast.parse(mt); print('merchant parse ok')
p=pathlib.Path('pandora_home.py'); t=p.read_text(); lines=t.splitlines(True)
for i,l in enumerate(lines):
    if 'ownerbuttons:edit:' in l and 'btn' in l:
        lines[i]=re.sub(r'storefront\.tr\(cid, "[^"]*", "[^"]*"\)','storefront.tr(cid, "تعديل الاسم", "Rename")',l); print('rename label',i+1,lines[i].strip()[:140])
    if 'ownerbuttons:icon:' in l and 'btn' in l:
        lines[i]=re.sub(r'storefront\.tr\(cid, "[^"]*", "[^"]*"\)','storefront.tr(cid, "إضافة أيقونة", "Add icon")',l); print('icon label',i+1,lines[i].strip()[:140])
t=''.join(lines); p.write_text(t); ast.parse(t); print('pandora parse ok')
def grep(fn,keys,ctx=6):
    ls=pathlib.Path(fn).read_text(errors='ignore').splitlines()
    for i,l in enumerate(ls):
        if any(k in l for k in keys):
            print('==',fn,i+1,l.strip()[:165])
            for j in range(i+1,min(i+1+ctx,len(ls))): print(' ',j+1,ls[j].strip()[:165])
grep('storefront.py',['def miniapp_url','def balance','def user_balance','welcome_image','def kb','def btn'],8)
grep('merchant_catalog.py',['def display_row','def brand_icon'],10)
grep('pandora_home.py',['HOME_BUTTONS =','HOME_BUTTONS='],30)
for fn in ['storefront.py','bot.py','pandora_home.py']:
    ls=pathlib.Path(fn).read_text(errors='ignore').splitlines()
    for i,l in enumerate(ls):
        if any(k in l.lower() for k in ['terms','howto','how_to','guide','شرح','الشروط']): print('TERM',fn,i+1,l.strip()[:165])
ls=pathlib.Path('animated_button_icons.py').read_text().splitlines()
print('animated lines',len(ls))
for i in range(110,len(ls)): print(i+1,ls[i].strip()[:165])
