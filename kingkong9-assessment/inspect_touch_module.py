"""Read-only ARM64 disassembly of the captured phone's FT8725 module."""
import argparse,hashlib,json,struct,sys
from pathlib import Path
P=Path(__file__).resolve().parent;out=P/'touch-bringup'
sys.path.insert(0,str(P.parent/'.tools/probe-tests'))
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
ap=argparse.ArgumentParser();ap.add_argument('symbols',nargs='+');args=ap.parse_args()
data=(out/'focaltech_touch_ft8725.ko').read_bytes()
assert hashlib.sha256(data).hexdigest()==json.loads((out/'driver-module.json').read_text())['sha256']
assert data[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',data,18)[0]==183
offset=struct.unpack_from('<Q',data,40)[0]
entry,count,names=struct.unpack_from('<HHH',data,58);assert entry==64
sections=[struct.unpack_from('<IIQQQQIIQQ',data,offset+i*entry) for i in range(count)]
def content(s):return data[s[4]:s[4]+s[5]]
def string(table,n):return table[n:table.index(0,n)].decode()
symbols={};tables={}
for index,s in enumerate(sections):
    if s[1]!=2:continue
    raw=content(s);names=content(sections[s[6]]);table=[]
    for p in range(0,len(raw),24):
        name,info,other,section,value,size=struct.unpack_from('<IBBHQQ',raw,p)
        name=string(names,name);table.append(name)
        if name:symbols[name]=(section,value,size)
    tables[index]=table
relocations={}
for s in sections:
    if s[1]!=4:continue
    raw=content(s)
    for p in range(0,len(raw),24):
        offset,info,addend=struct.unpack_from('<QQq',raw,p)
        relocations[(s[7],offset)]=(tables[s[6]][info>>32],info&0xffffffff,addend)
c=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
for name in args.symbols:
    assert name in symbols,name
    section,value,size=symbols[name];assert section<len(sections) and size>0
    lines=[f'{name}: offset={value:#x} size={size:#x}']
    for i in c.disasm(content(sections[section])[value:value+size],value):
        relocation=relocations.get((section,i.address))
        lines.append(f'{i.address:08x}: {i.mnemonic:8} {i.op_str}'+(f' ; {relocation}' if relocation else ''))
    (out/(name+'-disassembly.txt')).write_text('\n'.join(lines)+'\n')
    print(lines[0])
