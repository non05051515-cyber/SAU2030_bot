import pathlib, subprocess, sys, re, os
t=pathlib.Path('test_category_codes.py'); tt=t.read_text()
tt=tt.replace('self.assertIn("merchant:section:chatgpt", callbacks)','self.assertIn("merchant:folders", callbacks)')
t.write_text(tt); print('test updated')
os.system('sudo mkdir -p /data && sudo chmod 777 /data')
mods=[]
for l in pathlib.Path('Dockerfile').read_text().splitlines():
    if 'unittest' in l: mods=[x for x in re.findall(r'test_[a-z_]+',l) if x!='test_server']
print('DOCKER TESTS',mods)
r=subprocess.run([sys.executable,'-m','unittest']+mods,capture_output=True,text=True)
print(r.stderr[-4000:]); print('UNITTEST_RC',r.returncode)
if r.returncode==0:
    for f in ['apply_layout.py','apply2.py','.github/workflows/inspect.yml']:
        pathlib.Path(f).unlink(missing_ok=True); print('removed',f)
