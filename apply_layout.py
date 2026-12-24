import pathlib, ast, re
p=pathlib.Path('pandora_home.py'); lines=p.read_text().splitlines(True)
for i in range(130,220):
    if i<len(lines): print(i+1,len(lines[i])-len(lines[i].lstrip()),lines[i].strip()[:90])
start=next(i for i,l in enumerate(lines) if 'for pid, variant in VARIANTS' in l)
prev=''.join(lines[max(0,start-3):start])
if 'kind == "products"' not in prev and "kind == 'products'" not in prev:
    lines.insert(start,'        if kind == "products":\n')
    print('inserted products branch')
p.write_text(''.join(lines))
try:
    ast.parse(p.read_text()); print('pandora parse ok')
except Exception as e: print('pandora parse FAIL',e)
for f in ['bot.py','Dockerfile','merchant_catalog.py','animated_button_icons.py']:
    t=pathlib.Path(f).read_text(errors='ignore')
    print('==',f)
    for i,l in enumerate(t.splitlines()):
        if any(k in l for k in ['button_layout','merchant:folders','merchant:aikeys','all_products','api_keys','def folders','def aikeys','def shop','clean_label','icon_custom_emoji_id']):
            print(i+1,l.strip()[:160])
