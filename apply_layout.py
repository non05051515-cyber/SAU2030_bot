import pathlib, ast
m=pathlib.Path('merchant_catalog.py'); lines=m.read_text().splitlines(True); seen=0; out=[]
for l in lines:
    if l.strip().startswith('s.btn(') and 'merchant:refresh' in l:
        print('drop orphan',l.strip()[:120]); continue
    if '_back = ' in l:
        seen+=1
        if seen>1:
            ind=l[:len(l)-len(l.lstrip())]; l=ind+'_back = "merchant:shop"\n'; print('safe back',seen)
    if seen>1 and 'merchant:section:{category}:{page}' in l:
        l=l.replace('f"merchant:section:{category}:{page}"','"merchant:shop"')
    out.append(l)
mt=''.join(out); m.write_text(mt); ast.parse(mt); print('merchant parse ok')
def show(fn,a,b):
    ls=pathlib.Path(fn).read_text().splitlines(); print('==',fn,a,b)
    for i in range(a-1,min(b,len(ls))): print(i+1,ls[i].strip()[:165])
show('merchant_catalog.py',545,625)
def grep(fn,keys,ctx=8):
    ls=pathlib.Path(fn).read_text(errors='ignore').splitlines()
    for i,l in enumerate(ls):
        if any(k in l for k in keys):
            print('==',fn,i+1,l.strip()[:165])
            for j in range(i+1,min(i+1+ctx,len(ls))): print(' ',j+1,ls[j].strip()[:165])
grep('storefront.py',['def miniapp_url','def btn','def kb'],10)
grep('merchant_catalog.py',['def display_row','def brand_icon'],12)
grep('pandora_home.py',['HOME_BUTTONS'],34)
for fn in ['storefront.py','bot.py','pandora_home.py','product_details.py']:
    ls=pathlib.Path(fn).read_text(errors='ignore').splitlines()
    for i,l in enumerate(ls):
        if any(k in l.lower() for k in ['terms','howto','how_to']): print('TERM',fn,i+1,l.strip()[:165])
ls=pathlib.Path('animated_button_icons.py').read_text().splitlines(); print('animated lines',len(ls))
for i in range(105,len(ls)): print(i+1,ls[i].strip()[:165])
