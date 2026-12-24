import pathlib,re
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
# fix button_items inserted block indent/is_ar
lines=R('pandora_home.py').splitlines(True); out=[]
for l in lines:
 if 'kind == "navigation"' in l or 'kind == "sections"' in l or 'import button_layout as _bl' in l or 'import merchant_catalog as _mc' in l or 'NAV_BUTTONS.items()' in l or 'MINI_SECTION_ORDER]' in l:
  l='        '+l.lstrip()
  l=l.replace('is_ar','ar')
 out.append(l)
t=''.join(out)
# remove stray title line before title dict
t=re.sub(r'^.*"navigation": "Navigation", "sections": "Sections",\n(?=.*title = \{)','',t,flags=re.M)
W('pandora_home.py',t); print('pandora indent/title fixed')
print([l for l in R('merchant_catalog.py').splitlines() if 'merchant:section' in l][:10])
print('folders cb in mc', 'merchant:folders' in R('merchant_catalog.py'))
# payload test: animated only, no static fallback
t=R('test_button_layout.py')
if 'test_animated_only' not in t:
 t+='''\n\ndef test_animated_only_no_static_fallback():\n    import animated_button_icons as abi\n    for text in ["\\U0001f916 ChatGPT", "\\u25b6\\ufe0f YouTube", "\\U0001f3a8 Canva"]:\n        b = abi.decorate_button({"text": text, "callback_data": "merchant:section:chatgpt:0"}, {"merchant:section:chatgpt:0": "999"})\n        assert b["icon_custom_emoji_id"] == "999"\n        assert b["text"] and not b["text"][0].isspace()\n        assert abi.clean_label(b["text"]) == b["text"]\n'''
 W('test_button_layout.py',t); print('animated test added')
