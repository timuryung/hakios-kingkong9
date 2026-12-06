"""Resolve captured unslid frames using cache function boundaries and ObjC IMPs."""
import argparse,bisect,json,re
from pathlib import Path
P=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('revision');args=ap.parse_args()
assert re.fullmatch(r'[a-z0-9-]+',args.revision)
directory=P/f'xnu-bringup/checkpoint-54-avb-{args.revision}'
cache=json.loads((P/'userland-diagnostics/cache-objc-methods.json').read_text())
def describe(address):
    for image,info in cache.items():
        starts=info.get('function_starts',[])
        if not starts or not starts[0]<=address<starts[-1]:continue
        start=starts[bisect.bisect_right(starts,address)-1]
        names=[m['method'] for m in info['methods'] if m['address']==start]
        return f'{image}: {" / ".join(names) if names else "function@"+hex(start)}+{address-start:#x}'
    return 'No indexed function boundary; see raw trace'
lines=[]
for line in (directory/'device-console-ramoops.txt').read_text().splitlines():
    if 'sb address' not in line and 'LSD TRACE s' not in line:continue
    lines.append(line)
    for raw in re.findall(r'\b(?:0x)?([0-9a-f]{9})\b',line):
        lines.append(f'  {raw}: {describe(int(raw,16))}')
(directory/'startup-symbolication.txt').write_text('\n'.join(lines)+'\n')
print(f'Wrote {len(lines)} lines to {directory.name}/startup-symbolication.txt')
