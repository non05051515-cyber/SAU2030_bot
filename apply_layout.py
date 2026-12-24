import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
# decorate: animated only, fix icon_id
t=R('animated_button_icons.py')
t=re.sub(r'^.*result = dict\(button.*$', '        icon = button.get("icon_custom_emoji_id") or icons.get(icon_kind(button)) or icons.get("sparkles")\n        result = dict(button, text=clean_label(button["text"]) or button["text"])\n        if icon: result["icon_custom_emoji_id"] = icon', t, flags=re.M)
W('animated_button_icons.py',t); print('decorate fixed')
# pandora home_button url param, title nav/sections, menu row, dedup item_label
t=R('pandora_home.py')
t=t.replace('def home_button(storefront, cid, key, action=None, style=None):','def home_button(storefront, cid, key, action=None, style=None, url=None):')
t=t.replace('return storefront.btn(label, url=STORE_URL, icon=icon, style=style)','return storefront.btn(label, url=url or STORE_URL, icon=icon, style=style)')
t=t.replace('"shop": "Products"}','"shop": "Products", "navigation": "Navigation", "sections": "Sections"}')
if 'ownerbuttons:list:navigation' not in t:
 t=t.replace('[storefront.btn("Back", "admin")],','[storefront.btn("Navigation", "ownerbuttons:list:navigation:0", style="primary"), storefront.btn("Sections", "ownerbuttons:list:sections:0", style="primary")],\n            [storefront.btn("Back", "admin")],')
blk='''        if kind == "navigation":
            import button_layout as _bl
            choices = [(k, v[0], v[1]) for k, v in _bl.NAV_BUTTONS.items()]
        elif kind == "sections":
            import merchant_catalog as _mc
            choices = [(f"section:{k}", _mc.MINI_SECTION_NAMES.get(k, k), _mc.MINI_SECTION_NAMES.get(k, k)) for k in _mc.MINI_SECTION_ORDER]
'''
if t.count(blk)>1: t=t.replace(blk,'',1)
W('pandora_home.py',t); print('pandora fixed')
# test animated via decorate markup dict + sparkles icon, source assert list:navigation
t=R('test_button_layout.py')
t=re.sub(r'abi\.decorate\(.*?\[0\]\[0\]','abi.decorate({"inline_keyboard": [[{"text": text, "callback_data": "merchant:section:chatgpt:0"}]]}, {"sparkles": "999"})["inline_keyboard"][0][0]',t)
t=t.replace('ownerbuttons:navigation','ownerbuttons:list:navigation').replace('ownerbuttons:sections','ownerbuttons:list:sections')
W('test_button_layout.py',t); print('test fixed')
