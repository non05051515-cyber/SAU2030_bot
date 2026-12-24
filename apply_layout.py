import pathlib, ast, subprocess, sys, re, os
p=pathlib.Path('pandora_home.py'); t=p.read_text()
if 'def wallet_screen' not in t:
    fn='''    def wallet_screen(api, cid):
        try:
            bal = storefront.wallet_balance(cid)
        except Exception:
            bal = 0
        total = None
        try:
            row = storefront.db.execute("SELECT COALESCE(SUM(amount),0) FROM wallet_topups WHERE cid=? AND status='approved'", (cid,)).fetchone()
            total = row[0] if row else None
        except Exception:
            total = None
        lines = [storefront.tr(cid, "محفظتي", "My wallet"), storefront.tr(cid, f"المعرف: {cid}", f"ID: {cid}"), storefront.tr(cid, f"الرصيد الحالي: {bal}", f"Current balance: {bal}")]
        if total is not None:
            lines.append(storefront.tr(cid, f"إجمالي ما شحنته: {total}", f"Total topped up: {total}"))
        lines.append(storefront.tr(cid, "اختر طريقة الشحن:", "Choose a top-up method:"))
        rows = [[home_button(storefront, cid, "wallet_stars", "wallet:topup", style="primary")], [home_button(storefront, cid, "wallet_other", None, url=storefront.miniapp_url(), style="primary")], [__import__("button_layout").nav_btn(storefront, cid, "nav_back", "home")]]
        storefront.send(api, cid, chr(10).join(lines), storefront.kb(rows))
'''
    t=t.replace('    storefront.G["show_home"]',fn+'    storefront.G["show_wallet"] = wallet_screen\n    storefront.wallet_screen = wallet_screen\n    storefront.G["show_home"]',1)
    print('wallet inserted', 'def wallet_screen' in t)
p.write_text(t); ast.parse(t); print('pandora ok')
mods=[]
for l in pathlib.Path('Dockerfile').read_text().splitlines():
    if 'unittest' in l: mods=re.findall(r'test_[a-z_]+',l)
pathlib.Path('/tmp/sau_data').mkdir(exist_ok=True)
env=dict(os.environ, DATA_DIR='/tmp/sau_data', DB_PATH='/tmp/sau_data/test.db', DATABASE_PATH='/tmp/sau_data/test.db', SAU_DATA_DIR='/tmp/sau_data')
r=subprocess.run([sys.executable,'-m','unittest']+mods,capture_output=True,text=True,env=env)
print(r.stderr[-3500:]); print('UNITTEST_RC',r.returncode)
if r.returncode==0:
    for f in ['INSPECT.txt','apply_layout.py','apply2.py','.github/workflows/inspect.yml']:
        pathlib.Path(f).unlink(missing_ok=True); print('removed',f)
