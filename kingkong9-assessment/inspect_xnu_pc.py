import json,struct,sys
from pathlib import Path
root=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(root/'.tools/probe-tests'))
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
p=root/'kingkong9-assessment/components/xnu-arm64.experimental.macho'
b=p.read_bytes(); pc=int(sys.argv[1],0); off=32; segments=[]
for _ in range(struct.unpack_from('<I',b,16)[0]):
    cmd,size=struct.unpack_from('<II',b,off)
    if cmd==0x19:
        va,vs,fo,fs=struct.unpack_from('<QQQQ',b,off+24)
        segments.append((va,vs,fo,fs))
    if cmd==2: so,ns,st,ss=struct.unpack_from('<IIII',b,off+8)
    off+=size
symbols=[]
for i in range(ns):
    ix,typ,sect,desc,value=struct.unpack_from('<IBBHQ',b,so+16*i)
    if value<=pc and value:
        end=b.index(0,st+ix,st+ss)
        symbols.append((value,b[st+ix:end].decode(errors='replace')))
print('Nearest symbols:', sorted(symbols,reverse=True)[:4])
for va,vs,fo,fs in segments:
    if va<=pc<va+fs:
        begin=max(pc-32,va)
        for ins in Cs(CS_ARCH_ARM64,CS_MODE_ARM).disasm(b[fo+begin-va:fo+pc-va+64],begin):
            print(hex(ins.address),ins.mnemonic,ins.op_str)
