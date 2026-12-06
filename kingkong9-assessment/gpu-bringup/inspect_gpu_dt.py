"""Decode captured phone DT wiring; vendor sources alone are not board evidence."""
import hashlib, json, struct, sys
from pathlib import Path
P = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(P.parent / 'xnu-kernel-mtk-helio/tools'))
from devicetree import parse
data = (P / 'runtime-captures/20261204T223502.580730Z/live.dtb').read_bytes()
nodes = dict(parse(data))
phandles = {int.from_bytes(v['phandle'], 'big'): k for k, v in nodes.items() if 'phandle' in v}
found = []
for name, props in nodes.items():
    compatible = props.get('compatible', b'').rstrip(b'\0').decode(errors='replace').split('\0')
    if not any(word in name.lower() or any(word in c for c in compatible) for word in ('mali', 'gpufreq', 'mfg', 'spm', 'scpsys', 'apmixed', 'topckgen', 'infracfg_ao', 'mt6358', 'mt6366', 'pwrap')):
        continue
    item = {'node': name, 'compatible': compatible, 'properties_hex': {k: v.hex() for k, v in props.items()}}
    if 'reg' in props and len(props['reg']) % 16 == 0:
        item['registers'] = [{'base': hex(a), 'size': hex(b)} for a, b in struct.iter_unpack('>QQ', props['reg'])]
    item['referenced_nodes'] = {}
    for k in ('clocks', 'power-domains', 'vgpu-supply', 'vsram-supply', 'vsram_gpu-supply', '_vgpu-supply', '_vsram_gpu-supply'):
        value = props.get(k, b'')
        if value and len(value) % 4 == 0:
            item['referenced_nodes'][k] = [{'cell': n, 'node_if_phandle': phandles.get(n)} for n, in struct.iter_unpack('>I', value)]
    found.append(item)
result = {'source_sha256': hashlib.sha256(data).hexdigest(), 'scope': 'Captured Android FDT; raw properties retained. Reference cells after each phandle include arguments, not more phandles.', 'nodes': found}
(P / 'gpu-bringup/phone-dt-wiring.json').write_text(json.dumps(result, indent=2) + '\n')
for item in found:
    print(item['node'], item['compatible'], item.get('registers', []))
