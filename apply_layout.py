import pathlib
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
lines=R('pandora_home.py').splitlines(True); out=[]
for l in lines:
 s=l.rstrip('\n')
 if s.strip().startswith('("home_') and s.rstrip().endswith(')') and not s.rstrip().endswith('),'):
  l=s.rstrip()+',\n'
 out.append(l)
t=''.join(out)
t=t.replace('def home_button(storefront, cid, key, action, style=None):','def home_button(storefront, cid, key, action=None, style=None, url=None):')
t=t.replace('return storefront.btn(label, url=STORE_URL, icon=icon, style=style)','return storefront.btn(label, url=url or STORE_URL, icon=icon, style=style)')
W('pandora_home.py',t); print('commas/url fixed')
import ast; ast.parse(R('pandora_home.py')); print('pandora parse ok')
