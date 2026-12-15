"""Exercise the real AArch64 loader resume code in Unicorn, without a phone."""
import subprocess,tempfile
from pathlib import Path
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,arm64_const as a
import struct

base=Path(__file__).resolve().parents[2]
src=base/'xnu-kernel-mtk-helio/loader'
with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmp:
    path=Path(tmp)
    (path/'entry.c').write_text('#include "kingkong9_wifi_resume.h"\n')
    def linux(p):
        return '/mnt/'+p.drive[0].lower()+p.as_posix()[2:] if p.drive else p.as_posix()
    run=['wsl','-e'] if path.drive else []
    subprocess.run(run+['bash','-ec',"""
cd "$1"
clang --target=aarch64-linux-gnu -ffreestanding -mgeneral-regs-only -I"$2" -c entry.c
ld.lld --image-base=0 -Ttext=0x10000 -e kk9_enter --defsym=probe_enter=0x11000 --defsym=kk9_finish=0x12000 --defsym=__main_stack_bottom=0x40000 --defsym=__main_stack_top=0x48000 entry.o -o test.elf
llvm-nm test.elf > symbols
llvm-objcopy -O binary test.elf code.bin
""",'test',linux(path),linux(src)],check=True)
    syms={name:int(addr,16) for addr,kind,name in (s.split() for s in (path/'symbols').read_text().splitlines())}
    code=(path/'code.bin').read_bytes()
def reg(i):return getattr(a,'UC_ARM64_REG_X'+str(i))
for variant in ('ok','fault','unarmed','corrupt','range','unaligned','top'):
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    u.mem_map(0x10000,0x40000)
    u.mem_write(0x10000,code)
    pre=0x47540
    u.reg_write(a.UC_ARM64_REG_SP,pre)
    values=[0x1000*i+3 for i in range(31)]
    values[30]=0x13000
    for i,v in enumerate(values):u.reg_write(reg(i),v)
    if variant!='unarmed':
        u.emu_start(syms['kk9_enter'],0x11000,count=50)
        assert u.reg_read(a.UC_ARM64_REG_PC)==0x11000
        assert u.reg_read(reg(0))==values[0] and u.reg_read(reg(1))==values[1]
    for i in range(31):u.reg_write(reg(i),0x7777+i)
    msg=[0x210000000,2048,int(variant=='fault'),11,12,13]
    for i,v in enumerate(msg):u.reg_write(reg(i),v)
    u.reg_write(a.UC_ARM64_REG_SP,0x48000)
    if variant in ('corrupt','range','unaligned','top'):
        bad=dict(corrupt=pre-112,range=0x3ffe0,unaligned=0x47535,top=0x47ff0)[variant]
        u.mem_write(syms['kk9_saved_sp'],struct.pack('<QQ',bad,0 if variant=='corrupt' else bad^0xffffffffffffffff))
        dest=syms['kk9_bad_context']
    else:dest=0x12000 if variant=='unarmed' else 0x13000
    u.emu_start(syms['probe_returned'],dest,count=80)
    assert u.reg_read(a.UC_ARM64_REG_PC)==dest,variant
    if dest==0x13000:
        assert u.reg_read(a.UC_ARM64_REG_SP)==pre
        assert [u.reg_read(reg(i)) for i in range(18,31)]==values[18:]
        assert u.mem_read(syms['kk9_return_values'],48)==struct.pack('<6Q',*msg)
        assert u.mem_read(syms['kk9_saved_sp'],16)==bytes(16)
print('PASS 7 loader return contexts, including fault, corrupted and unarmed states')
