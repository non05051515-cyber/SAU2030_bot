import pathlib, ast
m=pathlib.Path('merchant_catalog.py'); lines=m.read_text().splitlines(True)
for i,l in enumerate(lines):
    if 'page = max(0, min(page,' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'pages = max(1, (len(candidates) + PAGE_SIZE - 1) // PAGE_SIZE)\n'+l; print('pages fixed',i+1)
mt=''.join(lines); m.write_text(mt); ast.parse(mt); print('merchant ok')
for fn in pathlib.Path('.').glob('*.py'):
    if fn.name.startswith('test_') or fn.name=='apply_layout.py': continue
    ls=fn.read_text(errors='ignore').splitlines()
    for i,l in enumerate(ls):
        low=l.lower()
        if any(k in low for k in ['"wallet"',"'wallet'",'wallet:','stars','topup','top_up','deposit','show_wallet','def wallet']):
            print('W',fn.name,i+1,l.strip()[:175])
ls=pathlib.Path('pandora_home.py').read_text().splitlines()
for i in range(54,170): print(i+1,ls[i].strip()[:170])
