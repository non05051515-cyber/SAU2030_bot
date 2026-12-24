import pathlib, ast, subprocess, sys, re
print(pathlib.Path('Dockerfile').read_text())
ls=pathlib.Path('pandora_home.py').read_text().splitlines()
for i,l in enumerate(ls):
    if l.startswith('def ') or l.startswith('    def ') or 'G[' in l or 'show_wallet' in l or 'def install' in l: print(i+1,l.strip()[:170])
mods=[]
for l in pathlib.Path('Dockerfile').read_text().splitlines():
    if 'unittest' in l: mods=re.findall(r'test_[a-z_]+',l)
print('DOCKER TESTS',mods)
r=subprocess.run([sys.executable,'-m','unittest']+mods,capture_output=True,text=True)
print(r.stderr[-3500:]); print('UNITTEST_RC',r.returncode)
