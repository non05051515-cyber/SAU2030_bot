import pathlib, ast
for fn in ['pandora_home.py','merchant_catalog.py']:
    p=pathlib.Path(fn); t=p.read_text()
    t=t.replace('\\U0001f511 ','').replace('\\U0001f916 ','')
    p.write_text(t); ast.parse(t); print(fn,'emoji escapes stripped, parse ok')
def show(fn,a,b):
    ls=pathlib.Path(fn).read_text().splitlines(); print('==',fn,a,b)
    for i in range(a-1,min(b,len(ls))): print(i+1,ls[i].strip()[:165])
show('pandora_home.py',30,165)
show('pandora_home.py',320,470)
show('merchant_catalog.py',430,620)
show('animated_button_icons.py',1,120)
