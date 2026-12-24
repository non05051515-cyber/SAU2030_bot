import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
lines=R('pandora_home.py').splitlines(True); out=[]
for l in lines:
 s=l.strip()
 if s.startswith('import button_layout as _bl') or s.startswith('import merchant_catalog as _mc') or s.startswith('return [(k,') or s.startswith('return [(f"section:'):
  l='            '+s.replace('ar else','True else')+'\n'
 out.append(l)
t=''.join(out)
t=re.sub(r'^\s*"navigation": "Navigation", "sections": "Sections",\n','',t,flags=re.M)
W('pandora_home.py',t); print('pandora body indent fixed')
# animated result indent: ensure result line indented 8 inside if icon_id
lines=R('animated_button_icons.py').splitlines(True); out=[]
for l in lines:
 if 'result = dict(button' in l: l='        '+l.strip()+'\n'
 out.append(l)
W('animated_button_icons.py',''.join(out)); print('animated indent fixed')
print([l.strip()[:180] for l in R('merchant_catalog.py').splitlines() if 'rows = []' in l or 'for product in' in l or 'for row in' in l][:20])
print('nav_folders', 'nav_folders' in R('merchant_catalog.py'))
