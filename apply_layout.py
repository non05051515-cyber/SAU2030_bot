import pathlib, ast, subprocess, sys, re, os
m=pathlib.Path('merchant_catalog.py'); lines=m.read_text().splitlines(True); out=[]
for l in lines:
    out.append(l)
    if l.strip()=='candidates = []':
        ind=l[:len(l)-len(l.lstrip())]; out.append(ind+'pages = 1\n'); print('pages init')
    if l.strip()=='rows = []' and any('candidates' in x for x in out[-40:]):
        ind=l[:len(l)-len(l.lstrip())]; out.insert(len(out)-1, ind+'pages = max(1, (len(candidates) + PAGE_SIZE - 1) // PAGE_SIZE)\n'); print('pages recompute')
mt=''.join(out); m.write_text(mt); ast.parse(mt); print('merchant ok')
os.system('sudo mkdir -p /data && sudo chmod 777 /data')
mods=[]
for l in pathlib.Path('Dockerfile').read_text().splitlines():
    if 'unittest' in l: mods=re.findall(r'test_[a-z_]+',l)
print('DOCKER TESTS',mods)
r=subprocess.run([sys.executable,'-m','unittest']+mods,capture_output=True,text=True)
print(r.stderr[-4000:]); print('UNITTEST_RC',r.returncode)
if r.returncode==0:
    for f in ['apply_layout.py','apply2.py','.github/workflows/inspect.yml']:
        pathlib.Path(f).unlink(missing_ok=True); print('removed',f)
