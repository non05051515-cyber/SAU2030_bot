import pathlib, ast
p=pathlib.Path('pandora_home.py'); t=p.read_text()
t=t.replace('f"ownerbuttons:icon:{kind}:{token}"','"ownerbuttons:icon:" + token')
p.write_text(t); ast.parse(t); print('pandora icon callback ok')
b=pathlib.Path('button_layout.py'); bt=b.read_text()
old='''    return s.btn(label, action, icon=icon, style=style, url=url, web_app=web_app)'''
new='''    try:
        return s.btn(label, action, icon=icon, style=style, url=url, web_app=web_app)
    except TypeError:
        button = s.btn(label, action, icon=icon, style=style)
        if isinstance(button, dict):
            if url:
                button.pop("callback_data", None); button["url"] = url
            if web_app:
                button.pop("callback_data", None); button["web_app"] = {"url": web_app} if isinstance(web_app, str) else web_app
        return button'''
if old in bt: bt=bt.replace(old,new); print('make_button fallback')
# reset also product/category name overrides and hidden flags
bt=bt.replace('for table in ("ui_button_labels", "category_icons", "ui_icons", "button_icons"):','for table in ("ui_button_labels", "category_icons", "ui_icons", "button_icons", "owner_button_hidden"):')
if 'product_text' not in bt:
    bt=bt.replace('    s.db.commit()','''    if "product_text" in tables:
        try:
            s.db.execute("DELETE FROM product_text WHERE field IN ('name', 'category_name')")
        except Exception:
            pass
    s.db.commit()''',1); print('reset product_text names')
b.write_text(bt); ast.parse(bt); print('button_layout ok')
m=pathlib.Path('merchant_catalog.py'); lines=m.read_text().splitlines(True)
for i,l in enumerate(lines):
    if 'section:{key}' in l and 'style="success"' in l:
        lines[i]=l.replace('style="success"','style="primary"'); print('folders primary',i+1)
mt=''.join(lines); m.write_text(mt); ast.parse(mt); print('merchant ok')
def show(fn,a,b):
    ls=pathlib.Path(fn).read_text().splitlines(); print('==',fn,a,b)
    for i in range(a-1,min(b,len(ls))): print(i+1,ls[i].strip()[:170])
show('pandora_home.py',55,170)
for fn in pathlib.Path('.').glob('*.py'):
    for i,l in enumerate(fn.read_text(errors='ignore').splitlines()):
        if l.startswith('def btn') or '    def btn' in l or 'btn =' in l[:12]: print('BTNDEF',fn,i+1,l.strip()[:170])
ls=pathlib.Path('merchant_catalog.py').read_text().splitlines()
for i,l in enumerate(ls):
    if 'pages' in l: print('PAGES',i+1,l.strip()[:170])
