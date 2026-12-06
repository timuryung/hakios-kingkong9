"""Build a headless Android handoff diagnostic; no phone writes, never called iOS."""
import gzip, hashlib, json, struct, subprocess, sys, tomllib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT/'kingkong9-assessment'
OUT = HERE/'entry-probe'
OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT/'xnu-kernel-mtk-helio/loader'))
from bootimg_v4 import parse as parse_boot
sys.path.insert(0,str(ROOT/'xnu-kernel-mtk-helio/tools'))
from devicetree import parse as parse_fdt
capture = HERE/'runtime-captures/20261204T223502.580730Z'
facts = json.loads((capture/'hardware-facts.json').read_text())
board = tomllib.loads((HERE/'port-draft/devices/kingkong9/board.toml').read_text())
assert board['name'] == 'kingkong9'
base = int(next(r['base'] for r in facts['iomem_regions'] if r['label']=='Kernel code'),16)
console = board['ramoops']['console']
assert any(r['label']=='ramoops:console' and int(r['base'],16)==console and
           r['bytes']==board['ramoops']['console_size'] for r in facts['iomem_regions'])
params = (capture/'ramoops-parameters.txt').read_text()
assert '/sys/module/ramoops/parameters/ecc\n0\n' in params
stock = HERE/'root-preparation/kingkong9-v33-magisk-boot.img'
stock_bytes = stock.read_bytes()
assert hashlib.sha256(stock_bytes).hexdigest() == '457d49733df628a5282e2b5c33d67f229972469fb2eb8c7b50b56f0dac6dea6d'
parts = parse_boot(stock_bytes)
kernel = gzip.decompress(parts['kernel'])
offset, kernel_size = struct.unpack_from('<QQ',kernel,8)
assert offset == 0 and base == 0x40000000
config = {'kernel_load':base,'text_offset':offset,'console':console,
          'console_bytes':board['ramoops']['console_size'],'rooted_boot_sha256':hashlib.sha256(stock_bytes).hexdigest()}
(OUT/'measured-config.json').write_text(json.dumps(config,indent=2)+'\n')
def linux(path):
    return '/mnt/c/'+str(path.relative_to('C:/')).replace('\\','/')
source = linux(ROOT/'xnu-kernel-mtk-helio/loader')
out = linux(OUT)
# Fixed workspace paths are quoted as shell literals; no user values are interpolated.
script = f'''#!/bin/bash
set -euo pipefail
clang --target=aarch64-linux-gnu -c '{source}/entry_probe.S' -o '{out}/entry.o'
ld.lld -Ttext={base:#x} --defsym=TEXT_OFFSET={offset:#x} --defsym=PROBE_CONSOLE={console:#x} --oformat=binary -e _start '{out}/entry.o' -o '{out}/entry.bin'
clang --target=aarch64-linux-gnu -c '{source}/entry_probe_chain.S' -o '{out}/chain.o'
ld.lld --image-base=0 -Ttext=0 --oformat=binary -e _start '{out}/chain.o' -o '{out}/chain.bin'
'''
(OUT/'compile.sh').write_text(script,newline='\n')
subprocess.run(['wsl.exe','-d','Ubuntu','--','bash',linux(OUT/'compile.sh')],check=True,timeout=180)
subprocess.run([sys.executable,str(ROOT/'xnu-kernel-mtk-helio/loader/chainboot.py'),str(stock),
               str(OUT/'entry.bin'),str(OUT/'entry-probe-boot.img'),str(OUT/'chain.bin'),
               '--partition-size',str(64<<20),'--allow-unsigned'],check=True)
packed = (OUT/'entry-probe-boot.img').read_bytes()
new = parse_boot(packed)
assert new['ramdisk'] == parts['ramdisk']
blob = gzip.decompress(new['kernel'])
size, = struct.unpack_from('<Q',blob,0x10)
length,stub_offset = struct.unpack_from('<QQ',blob,0x28)
assert length == len(kernel) and blob[0x40000:0x40000+length] == kernel
assert stub_offset >= 0x40000+length and stub_offset%16==0
assert blob[stub_offset:] == (OUT/'chain.bin').read_bytes()
assert size >= len(blob) and size >= 0x40000+kernel_size
nodes = dict(parse_fdt((capture/'live.dtb').read_bytes()))
memory_base,memory_size = struct.unpack('>QQ',nodes['/memory']['reg'])
assert memory_base <= base and base+size <= memory_base+memory_size
def disjoint(a,n,b,m): return a+n <= b or b+m <= a
for node in facts['reserved_memory']:
    for region in node['ranges']:
        assert disjoint(base,size,int(region['base'],16),region['bytes']),node
# The FDT reservation table is a separate source from /reserved-memory.
dtb=(capture/'live.dtb').read_bytes()
reserve_offset,=struct.unpack_from('>I',dtb,16)
while True:
    addr,n=struct.unpack_from('>QQ',dtb,reserve_offset)
    reserve_offset+=16
    if addr==n==0: break
    assert disjoint(base,size,addr,n),(hex(addr),hex(n))
start=int.from_bytes(nodes['/chosen']['linux,initrd-start'],'big')
end=int.from_bytes(nodes['/chosen']['linux,initrd-end'],'big')
assert start < end and disjoint(base,size,start,end-start)
(OUT/'uncompressed-probe.bin').write_bytes(blob)
report = {**config,'diagnostic_only':True,'xnu_included':False,'device_boot_tested':False,
          'kernel_bytes':length,'relocation_copy_bytes':(length+7)&~7,'stub_offset':stub_offset,
          'loaded_reservation_bytes':size,'reserved_memory_overlap':False,
          'captured_initrd_range':[hex(start),hex(end)],'actual_dtb_overlap_checked_at_runtime':True,
          'ramdisk_preserved':True,'image_bytes':len(packed),
          'image_sha256':hashlib.sha256(packed).hexdigest()}
(OUT/'build-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
