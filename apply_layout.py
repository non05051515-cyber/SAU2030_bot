import pathlib,re,ast
def R(p): return pathlib.Path(p).read_text()
def W(p,t): pathlib.Path(p).write_text(t)
# test animated via decorate(markup, icons)
t=R('test_button_layout.py')
t=t.replace('abi.decorate_button({"text": text, "callback_data": "merchant:section:chatgpt:0"}, {"merchant:section:chatgpt:0": "999"})','abi.decorate([[{"text": text, "callback_data": "merchant:section:chatgpt:0"}]], {"merchant:section:chatgpt:0": "999"})[0][0]')
W('test_button_layout.py',t); print('test fixed')
# merchant section top rows: insert after first rows=[] inside def section
src=R('merchant_catalog.py'); tree=ast.parse(src)
for n in tree.body:
 if isinstance(n,ast.FunctionDef) and n.name=='section':
  lines=src.splitlines(True)
  for i in range(n.lineno-1,n.end_lineno):
   if lines[i].strip()=='rows = []':
    indent=lines[i][:len(lines[i])-len(lines[i].lstrip())]
    ins=indent+'if category == "all_products":\n'+indent+'    rows.append([bl.nav_btn(s, cid, "nav_folders", "merchant:folders")])\n'+indent+'    rows.append([bl.nav_btn(s, cid, "nav_search", "search"), bl.nav_btn(s, cid, "nav_available", "merchant:section:available:0")])\n'
    if 'nav_folders' not in src:
     lines.insert(i+1,ins); W('merchant_catalog.py',''.join(lines)); print('section top inserted')
    break
  break
print('nav_folders now','nav_folders' in R('merchant_catalog.py'))
