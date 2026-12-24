import pathlib, ast
m=pathlib.Path('merchant_catalog.py'); mt=m.read_text()
mt=mt.replace('return s.btn(f"{name} | {price} | {stock}", f"mini:open:{i}", icon=icon)','return s.btn(f"{name} | {price} | {stock}", f"mini:open:{i}", icon=icon, style="success")')
mt=mt.replace('name = MINI_PRODUCTS[i][0]','name = s.ui_label(f"mini:{i}", MINI_PRODUCTS[i][0])')
m.write_text(mt); ast.parse(mt); print('merchant ok')
p=pathlib.Path('pandora_home.py'); lines=p.read_text().splitlines(True)
for i,l in enumerate(lines):
    if 'ownerbuttons:edit:' in l and 'btn' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'[storefront.btn(storefront.tr(cid, "تعديل الاسم", "Rename"), "ownerbuttons:edit:" + token, style="primary")],\n'; print('rename label fixed',i+1)
    if 'ownerbuttons:icon:' in l and 'btn' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'[storefront.btn(storefront.tr(cid, "إضافة أيقونة", "Add icon"), f"ownerbuttons:icon:{kind}:{token}", style="primary")],\n'; print('icon label fixed',i+1)
t=''.join(lines); p.write_text(t); ast.parse(t); print('pandora ok')
def show(fn,a,b):
    ls=pathlib.Path(fn).read_text().splitlines(); print('==',fn,a,b)
    for i in range(a-1,min(b,len(ls))): print(i+1,ls[i].strip()[:170])
show('pandora_home.py',355,480)
show('button_layout.py',1,120)
show('merchant_catalog.py',515,560)
for fn in ['storefront.py','pandora_home.py']:
    ls=pathlib.Path(fn).read_text(errors='ignore').splitlines()
    for i,l in enumerate(ls):
        if 'balance' in l.lower() and ('def ' in l or 'storefront.' in l or 's.' in l): print('BAL',fn,i+1,l.strip()[:170])
