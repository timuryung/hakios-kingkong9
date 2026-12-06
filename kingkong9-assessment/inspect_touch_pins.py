"""Extract pin-controller address banks from the saved phone FDT."""
import hashlib,json,struct,sys
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'xnu-kernel-mtk-helio/tools'))
from devicetree import parse
data=(P/'runtime-captures/20261204T223502.580730Z/live.dtb').read_bytes()
nodes=dict(parse(data));found=[]
for name,props in nodes.items():
    if b'mediatek,mt6789-pinctrl' not in props.get('compatible',b''):continue
    regs=list(struct.iter_unpack('>QQ',props['reg']))
    names=props.get('reg-names',b'').decode().strip('\0').split('\0')
    found.append({'node':name,'compatible':props['compatible'].decode(),
                  'register_banks':[{'index':i,'name':names[i] if i<len(names) else None,'base':r[0],'size':r[1]} for i,r in enumerate(regs)]})
assert len(found)==1
result={'source_sha256':hashlib.sha256(data).hexdigest(),'pin_controller':found[0]}
(P/'touch-bringup/pin-controller-wiring.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
