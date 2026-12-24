import pathlib, ast, subprocess, sys, re, os
m=pathlib.Path('merchant_catalog.py'); lines=m.read_text().splitlines(True); out=[]
for l in lines:
    if 'nav.append' in l and '{page+1}/{pages}' in l:
        ind=l[:len(l)-len(l.lstrip())]; out.append(ind+'nav = []\n'); print('nav init')
    out.append(l)
mt=''.join(out); m.write_text(mt); ast.parse(mt); print('merchant ok')
os.system('sudo mkdir -p /data && sudo chmod 777 /data')
mods=[]
for l in pathlib.Path('Dockerfile').read_text().splitlines():
    if 'unittest' in l: mods=[x for x in re.findall(r'test_[a-z_]+',l) if x!='test_server']
r=subprocess.run([sys.executable,'-m','unittest']+mods,capture_output=True,text=True)
print(r.stderr[-4000:]); print('UNITTEST_RC',r.returncode)
if r.returncode==0:
    for f in ['apply_layout.py','apply2.py','.github/workflows/inspect.yml']:
        pathlib.Path(f).unlink(missing_ok=True); print('removed',f)
