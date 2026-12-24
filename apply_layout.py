import pathlib, re, sys
def read(p): return pathlib.Path(p).read_text()
def write(p,t): pathlib.Path(p).write_text(t)
def rep(p, old, new, name, count=1):
    t=read(p)
    if old not in t:
        print('MISS',p,name); return False
    write(p,t.replace(old,new,count)); print('OK',p,name); return True
def rep_re(p, pat, new, name, flags=0):
    t=read(p); t2,n=re.subn(pat,new,t,count=1,flags=flags)
    print(('OK ' if n else 'MISS '),p,name,n)
    if n: write(p,t2)
    return bool(n)

# --- bot.py: install shared builder+reset before home/catalog rendering ---
rep_re('bot.py', r'(import [^\n]*pandora_home[^\n]*)', r'\1\nimport button_layout', 'import button_layout')
if 'button_layout.install' not in read('bot.py'):
    rep_re('bot.py', r'([ \t]*)pandora_home\.install\(storefront\)', r'\1button_layout.install(storefront)\n\1pandora_home.install(storefront)', 'install button_layout')

# --- pandora_home: home rows like reference, existing callbacks only ---
ph=read('pandora_home.py')
print('pandora defs', re.findall(r'^def (\w+)', ph, re.M))
print('home keys', sorted(set(re.findall(r'home_\w+', ph))))
store=read('storefront.py')
for cb in ['terms','faq','howto','welcome_image','welcome','owner','support']:
    print('callback',cb, store.count('"'+cb+'"')+ph.count('"'+cb+'"'))
# reorder: support full-width danger row after referrals/orders; terms/howto row
rep_re('pandora_home.py',
    r"\[b\('home_referrals'[^\]]*\],\s*\[b\('home_support'[^\]]*\],",
    "[b('home_referrals','referrals'), b('home_orders','orders')],\n            [b('home_support','support',style='danger')],",
    'home support row')
# if orders row duplicated later, drop a standalone orders row
t=read('pandora_home.py')
if t.count("b('home_orders'")>1:
    t=re.sub(r"\s*\[b\('home_orders'[^\]]*\],",'',t,count=1); write('pandora_home.py',t); print('dedup orders')
# products blue + wallet row already; ensure products style primary
rep_re('pandora_home.py', r"b\('home_products','shop'(?:,style='\w+')?\)", "b('home_products','shop',style='primary')", 'products blue')
rep_re('pandora_home.py', r"b\('home_website'([^)]*)\)", r"b('home_website'\1)", 'website noop')
# admin row: owner + edit buttons + welcome image (existing callbacks if present)
welcome_cb='welcome_image' if 'welcome_image' in store+ph else 'welcome'
rep_re('pandora_home.py', r"rows\.append\(\[b\('home_owner'[^\]]*\]\)",
    f"rows.append([b('home_owner','owner'), b('home_ownerbuttons','ownerbuttons'), b('home_welcome','{welcome_cb}')])",
    'admin row')
# editor groups: add navigation group row
rep_re('pandora_home.py', r"(ownerbuttons:categories[^\n]*\n)",
    r"\1            [s.btn('🧭 التنقل' if ar else '🧭 Navigation','ownerbuttons:navigation',style='primary')],\n",
    'navigation group')

# --- merchant_catalog: all-products first, folders, green, counter, red nav ---
mc=read('merchant_catalog.py')
print('merchant defs', re.findall(r'^def (\w+)', mc, re.M))
if 'import button_layout' not in mc:
    rep_re('merchant_catalog.py', r'^(import [^\n]+\n)', r'\1import button_layout as bl\n', 'import bl')
# display_row green + display-only rename
rep_re('merchant_catalog.py', r"style=product_style\(p\)", "style='success'", 'display green')
# section product buttons green
t=read('merchant_catalog.py')
t=t.replace("style='danger' if not available else 'success'", "style='success'")
write('merchant_catalog.py',t)
# shop() -> all products list (section all_products)
rep_re('merchant_catalog.py', r'def shop\(api, cid, mid=None\):.*?\n(?=def )',
    'def shop(api, cid, mid=None):\n    return section(api, cid, "all_products", 0, mid=mid)\n\n\n',
    'shop all products', flags=re.S)
# folders function + callback
if 'def folders(' not in read('merchant_catalog.py'):
    folders='''def folders(api, cid, mid=None):
    s=storefront; lang=s.lang(cid); ar=lang=="ar"
    rows=[]
    for slug,(ar_name,en_name,icon) in SECTIONS.items():
        if slug in ("all_products","available"): continue
        count=len(section_products(slug,lang))
        label=s.ui_label(f"section:{slug}", ar_name if ar else en_name)
        rows.append([s.btn(f"{label} ({count})", f"merchant:section:{slug}:0", icon=s.ui_icon(f"section:{slug}") or icon, style="primary")])
    rows.append([bl.nav_btn(s,cid,"nav_back","shop"), bl.nav_btn(s,cid,"nav_main","home")])
    title="📁 الأقسام" if ar else "📁 Sections"
    return s.show(api,cid,mid,title,rows)


'''
    rep_re('merchant_catalog.py', r'(def section\()', folders+r'\1', 'folders fn')
rep_re('merchant_catalog.py', r'(elif data\.startswith\("merchant:section:"\):)',
    'elif data=="merchant:folders":\n            return folders(api,cid,mid)\n        \\1', 'folders callback')
print('done')
