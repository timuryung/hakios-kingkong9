"""Read-only extraction/disassembly of the official phone UFS module."""
from pathlib import Path
import hashlib,json,struct,sys
P=Path(__file__).resolve().parent;ROOT=P.parent
sys.path.insert(0,str(ROOT/'.tools/probe-tests'))
import lz4.block
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
out=P/'storage-loader'
vendor=ROOT/'stock-firmware/extracted/CUBOT_KINGKONG_9_D071C_V33_20260618132719/vendor_boot.img'
v=vendor.read_bytes();assert v[:8]==b'VNDRBOOT'
page=struct.unpack_from('<I',v,12)[0];size=struct.unpack_from('<I',v,24)[0]
blob=v[page:page+size];assert blob[:4]==bytes.fromhex('02214c18')
pos=4;raw=bytearray()
while pos<len(blob):
    n=struct.unpack_from('<I',blob,pos)[0];pos+=4
    if not n:break
    assert n<=9<<20
    raw+=lz4.block.decompress(blob[pos:pos+n],uncompressed_size=8<<20);pos+=n
i=0;data=None
while i+110<=len(raw):
    if raw[i:i+6]!=b'070701':i+=4;continue
    fields=[int(raw[i+j:i+j+8],16) for j in range(6,110,8)];size=fields[6];namesz=fields[11]
    name=raw[i+110:i+110+namesz-1].decode();start=(i+110+namesz+3)&~3
    if name=='lib/modules/ufs-mediatek-mod.ko':data=bytes(raw[start:start+size])
    i=(start+size+3)&~3
assert data is not None and data[:6]==b'\x7fELF\x02\x01'
(out/'stock-ufs-mediatek.ko').write_bytes(data)
shoff=struct.unpack_from('<Q',data,40)[0];shsize,shnum,shstr=struct.unpack_from('<HHH',data,58)
secs=[struct.unpack_from('<IIQQQQIIQQ',data,shoff+i*shsize) for i in range(shnum)]
get=lambda s:data[s[4]:s[4]+s[5]]
strings=get(secs[shstr]);cstring=lambda b,i:b[i:b.index(0,i)].decode()
symsec=next(s for s in secs if s[1]==2);symstrings=get(secs[symsec[6]])
symbols=[]
for i in range(0,symsec[5],24):
    name,info,other,section,value,size=struct.unpack_from('<IBBHQQ',data,symsec[4]+i)
    symbols.append((cstring(symstrings,name),section,value,size))
relocs={}
for s in secs:
    if s[1]!=4:continue
    for i in range(0,s[5],24):
        offset,info,addend=struct.unpack_from('<QQq',data,s[4]+i)
        relocs[s[7],offset]=(symbols[info>>32][0],addend)
dis=Cs(CS_ARCH_ARM64,CS_MODE_ARM);lines=[]
for name,section,value,size in symbols:
    if name not in ('ufs_mtk_device_reset','ufs_mtk_host_reset','ufs_mtk_hce_enable_notify','ufs_mtk_pre_link','ufs_mtk_link_startup_notify'):continue
    lines.append(f'\n{name}: section={cstring(strings,secs[section][0])} offset=0x{value:x} bytes={size}')
    for ins in dis.disasm(get(secs[section])[value:value+size],value):
        relocation=relocs.get((section,ins.address))
        lines.append(f'{ins.address:08x} {ins.mnemonic:8} {ins.op_str}'+(f'  RELOC {relocation}' if relocation else ''))
(out/'stock-ufs-reset-disassembly.txt').write_text('\n'.join(lines)+'\n')
report={'vendor_boot_sha256':hashlib.sha256(v).hexdigest(),'ufs_module_sha256':hashlib.sha256(data).hexdigest(),
        'source':str(vendor),'read_only':True}
(out/'stock-ufs-provenance.json').write_text(json.dumps(report,indent=2)+'\n')
print('\n'.join(lines[:130]))
