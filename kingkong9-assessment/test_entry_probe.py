"""Execute the actual probe and relocation stub in Unicorn, with guarded memory.
This tests CPU/copy behavior, not MediaTek firmware or a real Android boot.
"""
import json, struct, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'.tools/probe-tests'))
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import *
OUT=ROOT/'kingkong9-assessment/entry-probe'
report=json.loads((OUT/'build-verification.json').read_text())
full=(OUT/'uncompressed-probe.bin').read_bytes()
entry=(OUT/'entry.bin').read_bytes()
chain=(OUT/'chain.bin').read_bytes()
base=report['kernel_load']; console=report['console']
marker=b'HAKIOS entry-probe v1: ARM64 entry reached; chaining stock Android\n'
results=[]

def run(label, blob, el=1, overlap=False, cache=False):
    blob=bytearray(blob)
    image_size,=struct.unpack_from('<Q',blob,0x10)
    length,stub=struct.unpack_from('<QQ',blob,0x28)
    expected=bytes(blob[0x40000:0x40000+length])
    uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    uc.mem_map(base,image_size)
    uc.mem_write(base,bytes(blob))
    uc.mem_map(console,0x40000)
    uc.mem_write(console,b'\xa5'*0x40000)
    dtb=base+0x1000 if overlap else 0x50000000
    if not overlap: uc.mem_map(dtb,0x1000)
    fdt=struct.pack('>II',0xd00dfeed,40)+bytes(32)
    uc.mem_write(dtb,fdt)
    uc.reg_write(UC_ARM64_REG_PSTATE,0x3c5 if el==1 else 0x3c9)
    # SCTLR_EL1/EL2: MMU disabled; cache bit optionally tests refusal.
    uc.cpr_write(3,0 if el==1 else 4,1,0,0,4 if cache else 0)
    uc.reg_write(UC_ARM64_REG_X0,dtb)
    reached=[]
    def stop_at_return(engine,address,size,user):
        reached.append(address)
        if len(reached)==2: engine.emu_stop()
    uc.hook_add(UC_HOOK_CODE,stop_at_return,begin=base,end=base)
    uc.emu_start(base,base+image_size,timeout=45_000_000,count=40_000_000 if not(overlap or cache) else 1000)
    if overlap or cache:
        assert len(reached)==1,label
        assert bytes(uc.mem_read(console,0x40000))==b'\xa5'*0x40000,label
    else:
        assert len(reached)==2,(label,hex(uc.reg_read(UC_ARM64_REG_PC)))
        assert bytes(uc.mem_read(base,length))==expected,label
        assert bytes(uc.mem_read(base+stub,len(chain)))==chain,label
        assert bytes(uc.mem_read(dtb,40))==fdt,label
        assert uc.reg_read(UC_ARM64_REG_X0)==dtb,label
        assert all(uc.reg_read(r)==0 for r in (UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3)),label
        log=bytes(uc.mem_read(console,12+len(marker)))
        assert struct.unpack('<III',log[:12])==(0x43474244,len(marker),len(marker)),label
        assert log[12:]==marker,label
        assert bytes(uc.mem_read(console+len(log),64))==b'\xa5'*64,label
    results.append({'case':label,'passed':True})
    print(label,'PASS',flush=True)

run('EL1 complete stock-kernel relocation',full)
small_kernel=bytes(range(256))*16+b'abcd'  # non-eight-aligned source, like stock
small=bytearray(entry)+bytearray(0x40000-len(entry))+small_kernel
small+=bytes(-len(small)%16)
stub=len(small)
small+=chain
struct.pack_into('<Q',small,0x10,(len(small)+4095)&~4095)
struct.pack_into('<QQ',small,0x28,len(small_kernel),stub)
run('EL2 short nonaligned-kernel relocation',small,el=2)
run('Refuses overlapping DTB before log/copy',small,overlap=True)
run('Refuses enabled data cache before log/copy',small,cache=True)
(OUT/'emulator-tests.json').write_text(json.dumps({'actual_binary_tested':True,'image_sha256':report['image_sha256'],'tests':results,'device_execution_proven':False},indent=2)+'\n')
