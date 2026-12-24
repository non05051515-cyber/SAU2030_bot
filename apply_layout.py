import pathlib, ast
p=pathlib.Path('pandora_home.py'); t=p.read_text()
if 'wallet_stars' not in t:
    t=t.replace('("home_ai_keys",','("wallet_stars", "نجوم تيليجرام", "Telegram Stars"),\n    ("wallet_other", "طرق دفع أخرى", "Other payment methods"),\n    ("home_ai_keys",',1)
    print('wallet keys added')
if 'def wallet_screen' not in t:
    fn='''    def wallet_screen(api, cid):
        ar = storefront.tr(cid, "ar", "en") == "ar"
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
        storefront.send(api, cid, "\\n".join(lines), storefront.kb(rows))
'''
    t=t.replace('    G["show_owner_panel"]',fn+'    G["show_wallet"] = wallet_screen\n    storefront.wallet_screen = wallet_screen\n    G["show_owner_panel"]',1)
    print('wallet_screen added')
if 'account card' not in t:
    lines=t.splitlines(True); done=False
    for i,l in enumerate(lines):
        if 'def home' in l:
            for j in range(i,i+40):
                if lines[j].strip().startswith('rows = ['):
                    ind=lines[j][:len(lines[j])-len(lines[j].lstrip())]
                    lines[j]=ind+'try:\n'+ind+'    _bal = storefront.wallet_balance(cid)\n'+ind+'except Exception:\n'+ind+'    _bal = 0\n'+ind+'text = storefront.tr(cid, f"المعرف: {cid}\\nالرصيد الحالي: {_bal}\\n\\n", f"ID: {cid}\\nCurrent balance: {_bal}\\n\\n") + text  # account card\n'+lines[j]
                    done=True; print('home card',j+1); break
            break
    t=''.join(lines)
p.write_text(t); ast.parse(t); print('pandora parse ok')
import subprocess,sys
r=subprocess.run([sys.executable,'-m','unittest','test_category_codes','test_button_layout','-v'],capture_output=True,text=True)
print(r.stdout[-3000:]); print(r.stderr[-3000:]); print('UNITTEST_RC',r.returncode)
