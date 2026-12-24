import pathlib, ast, subprocess, sys
m=pathlib.Path('merchant_catalog.py'); lines=m.read_text().splitlines(True)
for i,l in enumerate(lines):
    if 'nav.append(bl.nav_btn(s, cid, "nav_next"' in l:
        ind=l[:len(l)-len(l.lstrip())]; lines[i]=ind+'pages = max(1, (len(candidates) + PAGE_SIZE - 1) // PAGE_SIZE)\n'+l; print('pages at use',i+1); break
mt=''.join(lines); m.write_text(mt); ast.parse(mt); print('merchant ok')
p=pathlib.Path('pandora_home.py'); t=p.read_text(); print('wallet_screen present', 'def wallet_screen' in t)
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
    lines=t.splitlines(True)
    for i,l in enumerate(lines):
        if 'def action(' in l:
            lines[i]=fn+'    G["show_wallet"] = wallet_screen\n    storefront.wallet_screen = wallet_screen\n'+l; print('wallet inserted before action',i+1); break
    t=''.join(lines)
p.write_text(t); ast.parse(t); print('pandora ok')
r=subprocess.run([sys.executable,'-m','unittest','test_category_codes','test_button_layout','test_ai_sections','test_admin_icons','-v'],capture_output=True,text=True)
print(r.stderr[-4000:]); print('UNITTEST_RC',r.returncode)
