import pathlib
lines=pathlib.Path('pandora_home.py').read_text().splitlines(True)
for i in range(180,215):
 if i<len(lines): print(i+1,len(lines[i])-len(lines[i].lstrip()),lines[i].strip()[:80])
# normalize products block starting at for pid line
start=next(i for i,l in enumerate(lines) if 'for pid, variant in VARIANTS' in l)
levels=[12,16,16,20,12,16,12,16,12,16,12]
for j,lv in enumerate(levels):
 if start+j<len(lines): lines[start+j]=' '*lv+lines[start+j].lstrip()
pathlib.Path('pandora_home.py').write_text(''.join(lines))
import ast; ast.parse(pathlib.Path('pandora_home.py').read_text()); print('pandora parse ok')
