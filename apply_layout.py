import pathlib, ast, json, re
p=pathlib.Path('pandora_home.py'); lines=p.read_text().splitlines()
for i in range(215,345):
    if i<len(lines): print(i+1,len(lines[i])-len(lines[i].lstrip()),lines[i].strip()[:120])
for fn in ['catalog.json','imported_catalog.json']:
    try:
        d=json.loads(pathlib.Path(fn).read_text())
        print(fn,type(d).__name__, list(d.keys())[:10] if isinstance(d,dict) else len(d))
        s=json.dumps(d,ensure_ascii=False)
        for m in re.finditer(r'.{0,60}API.{0,80}',s): print('APICTX',m.group(0)[:150])
    except Exception as e: print(fn,'FAIL',e)
mc=pathlib.Path('merchant_catalog.py').read_text().splitlines()
for i,l in enumerate(mc):
    if l.startswith('def catalog') or l.startswith('def ai_catalog') or l.startswith('def display_groups') or 'AI_SECTIONS' in l or 'api_keys' in l:
        print('MC',i+1,l.strip()[:160])
        for j in range(i+1,min(i+16,len(mc))): print('  ',j+1,mc[j].strip()[:160])
