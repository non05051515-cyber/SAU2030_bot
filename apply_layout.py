import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
t=R('pandora_home.py')
# missing commas in HOME_BUTTONS entries
t=re.sub(r'(\("home_(?:settings|ownerbuttons|welcome|ai_keys)"[^\n]*\))\n',r'\1,\n',t)
t=t.replace('def home_button(storefront, cid, key, action=None, style=None):','def home_button(storefront, cid, key, action=None, style=None, url=None):')
t=t.replace('return storefront.btn(label, url=STORE_URL, icon=icon, style=style)','return storefront.btn(label, url=url or STORE_URL, icon=icon, style=style)')
# rename AI -> API exactly (unicode escapes in source)
t=t.replace('\\u0645\\u0641\\u0627\\u062a\\u064a\\u062d AI','\\u0645\\u0641\\u0627\\u062a\\u064a\\u062d API')
# title dict add navigation/sections before closing brace of title dict
t=re.sub(r'(title = \{[^}]*)(\})',r'\1, "navigation": "Navigation", "sections": "Sections" \2',t,count=1)
# detail hide only products/categories/shop
t=t.replace('if kind != "home":','if kind not in ("home", "navigation", "sections"):')
W('pandora_home.py',t); print('pandora commas/api/title fixed')
# folders include api_keys + ai_accounts with counter, editable section:api_keys label default مفاتيح API
t=R('merchant_catalog.py')
if 'api_keys' not in t.split('def folders')[1].split('def ')[0] if 'def folders' in t else True:
 t=t.replace('for key in MINI_SECTION_ORDER:','for key in list(MINI_SECTION_ORDER) + [k for k in ("api_keys", "ai_accounts") if k not in MINI_SECTION_ORDER]:',1)
W('merchant_catalog.py',t); print('folders api_keys included')
# report API products from central catalog files
import json
for f in ['catalog.json','imported_catalog.json']:
 try:
  d=json.load(open(f)); print(f, str(d)[:2000])
 except Exception as e: print(f,e)
