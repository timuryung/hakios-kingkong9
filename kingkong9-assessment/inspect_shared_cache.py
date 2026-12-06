"""Read-only disassembly of addresses from the phone's unslid crash log."""
import argparse,struct,sys
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'.tools/probe-tests'))
from capstone import Cs,CS_ARCH_ARM64,CS_MODE_ARM
root=Path(r'\\wsl.localhost\Ubuntu\home\port-builder\hakios-kingkong9\system\20F66__iPhone10,3_6')
ap=argparse.ArgumentParser();ap.add_argument('addresses',nargs='+');ap.add_argument('--bytes',type=int,default=160);ap.add_argument('--strings',action='store_true');args=ap.parse_args()
maps=[]
for path in root.glob('dyld_shared_cache_arm64*'):
    if not path.is_file():continue
    with path.open('rb') as f:
        header=f.read(0x200)
        if not header.startswith(b'dyld_v1'):continue
        offset,count=struct.unpack_from('<II',header,16)
        assert count<64
        f.seek(offset)
        for _ in range(count):
            address,size,fo,mp,ip=struct.unpack('<QQQII',f.read(32));maps.append((address,size,fo,path))
def read(address,n):
    for start,size,offset,path in maps:
        if start<=address and address+n<=start+size:
            with path.open('rb') as f:f.seek(offset+address-start);return f.read(n)
    return b''
c=Cs(CS_ARCH_ARM64,CS_MODE_ARM)
for arg in args.addresses:
    addr=int(arg,16)
    print('\nADDRESS',hex(addr))
    if args.strings:
        data=read(addr,128);print(repr(data))
        for value in struct.unpack('<'+str(len(data)//8)+'Q',data[:len(data)//8*8]):
            candidate=read(value&0x0000000fffffffff,192)
            if candidate:print(hex(value),repr(candidate))
    else:
        for ins in c.disasm(read(addr-96,args.bytes),addr-96):print(hex(ins.address),ins.mnemonic,ins.op_str)
