from pathlib import Path
import sys,json,struct
p=Path(__file__).resolve().parent
sys.path.insert(0,str(p.parent.parent/'xnu-kernel-mtk-helio/tools'))
from devicetree import parse
nodes=dict(parse((Path((p/'latest-android-capture.txt').read_text().strip())/'device-tree.dtb').read_bytes()))
result={}
for name,props in nodes.items():
    if any(s in name.rsplit('/',1)[-1].lower() for s in ('clkbuf','clock_buffer','pmif','pwrap','srclken')):
        result[name]={k:(v.decode('ascii').rstrip('\0') if k in ('compatible','reg-names','mediatek,clkbuf-conn-inf-target') else v.hex()) for k,v in props.items()}
(p/'clock-device-tree.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
