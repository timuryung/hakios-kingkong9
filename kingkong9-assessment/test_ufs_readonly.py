"""Run the compiled ARM64 UFS probe against strict success/failure fixtures."""
import argparse,hashlib,json,struct,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'.tools/probe-tests'))
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_INSN
from unicorn.arm64_const import *
from checkpoint_ufs_model import UfsReadModel
parser=argparse.ArgumentParser();parser.add_argument('--revision',default='ufs-link-v4');args=parser.parse_args()
assert args.revision in ('ufs-link-v4',)
P=ROOT/'kingkong9-assessment';OUT=P/('storage-loader/native-read-tests-'+args.revision);OUT.mkdir(exist_ok=True)
candidate=P/('xnu-bringup/checkpoint-53-avb-'+args.revision)
report=json.loads((candidate/'build-verification.json').read_text());cfg=report['config']
assert hashlib.sha256((candidate/'ufs_readonly.h').read_bytes()).hexdigest()==report['ufs_driver_source_sha256']
measured=json.loads((P/'xnu-bringup/checkpoint-53-avb-ufs-snapshot/ufs-snapshot.json').read_text())
source='''#include <stdint.h>
#include "checkpoint_config.h"
static uint64_t ticks(void) { uint64_t t; __asm__ volatile("mrs %0, cntvct_el0" : "=r"(t));return t; }
#define URO_TICKS() ticks()
#define URO_FREQ() 24000000ULL
#define URO_RD(o) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o)))
#define URO_WR(o,v) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o))=(v))
#define URO_BARRIER() __asm__ volatile("dsb sy" : : : "memory")
#include "ufs_readonly.h"
volatile struct uro_result result;
void test_start(void) {struct uro_result r=uro_probe();volatile uint8_t *d=(volatile uint8_t *)&result;const uint8_t *s=(const uint8_t *)&r;for(unsigned i=0;i<sizeof(r);i++) d[i]=s[i];}
'''
(OUT/'probe-test.c').write_text(source,newline='\n')
linux=lambda p:'/mnt/c/'+str(p.relative_to('C:/')).replace('\\','/')
out=linux(OUT);loader=linux(ROOT/'xnu-kernel-mtk-helio/loader');config=linux(candidate)
script=f'''set -euo pipefail
clang --target=aarch64-linux-gnu -ffreestanding -nostdlib -fno-builtin -fno-stack-protector -mgeneral-regs-only -mstrict-align -Os -Wall -Wextra -Werror -I'{config}' -c '{out}/probe-test.c' -o '{out}/probe-test.o'
ld.lld --image-base=0 -Ttext=0x100000 -e test_start '{out}/probe-test.o' -o '{out}/probe-test.elf'
nm -n '{out}/probe-test.elf' > '{out}/symbols.txt'
'''
(OUT/'compile.sh').write_text(script,newline='\n')
subprocess.run(['wsl.exe','-d','Ubuntu','--','bash',linux(OUT/'compile.sh')],check=True,timeout=180)
symbols={line.split()[-1]:int(line.split()[0],16) for line in (OUT/'symbols.txt').read_text().splitlines() if len(line.split())==3}
scenarios={'success':(0,1),'hce-off':(1,0),'busy':(1,0),'task-busy':(1,0),'wrong-cap':(1,0),
           'wrong-version':(1,0),'pending-status':(1,0),'auto-hibernate':(1,0),
           'old-write':(0,1),'old-rpmb':(0,1),'old-crypto':(0,1),'old-dma-outside':(0,1),
           'base-changed':(100,0),'descriptor-corrupt':(4,0),'stop-stuck':(3,0),
           'timeout-cancellable':(5,1),'timeout-uncancellable':(100,1),
           'ocs-error':(6,1),'check-condition':(6,1),'short-response':(6,1),'wrong-data':(7,1),
           'startup-reset':(0,1),'startup-reset-pending':(0,1),'reset-recurs':(8,0),
           'unexplained-uic':(8,0),'lane-error':(8,0),'data-link-error':(8,0),'new-link-error':(100,1),
           'link-hibern8':(9,0),'link-down':(9,0),'host-not-idle':(9,0),'peer-communication-failure':(100,1)}
results=[]
for scenario,(status,commands) in scenarios.items():
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM);u.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
    u.mem_map(0x100000,0x100000)
    elf=(OUT/'probe-test.elf').read_bytes()
    phoff=struct.unpack_from('<Q',elf,32)[0];phsize,phnum=struct.unpack_from('<HH',elf,54)
    for index in range(phnum):
        kind,flags,off,va,pa,fs,ms,alignment=struct.unpack_from('<IIQQQQQQ',elf,phoff+index*phsize)
        if kind==1 and va>=0x100000:
            assert va+ms<=0x200000
            if fs:u.mem_write(va,elf[off:off+fs])
    u.reg_write(UC_ARM64_REG_SP,0x1f0000);u.reg_write(UC_ARM64_REG_X30,0x200000)
    area=cfg['PROBE_UFS_AREA'];u.mem_map(area-4096,20480)
    guard=bytes([0x6b])*4096;u.mem_write(area-4096,guard);u.mem_write(area+12288,guard)
    model=UfsReadModel(u,cfg,measured,scenario)
    counter=[0]
    def mrs(engine,reg,cp,user):
        if (cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)!=(3,3,14,0,2):return 0
        counter[0]+=100000;engine.reg_write(reg,counter[0]);engine.reg_write(UC_ARM64_REG_PC,engine.reg_read(UC_ARM64_REG_PC)+4);return 1
    u.hook_add(UC_HOOK_INSN,mrs,aux1=UC_ARM64_INS_MRS)
    u.emu_start(symbols['test_start'],0x200000,timeout=5_000_000,count=10_000_000)
    assert u.reg_read(UC_ARM64_REG_PC)==0x200000,scenario
    raw=bytes(u.mem_read(symbols['result'],168));actual,restored,issued=struct.unpack_from('<III',raw)
    assert (actual,issued)==(status,commands),(scenario,actual,issued,raw.hex())
    assert restored==int(status!=100),(scenario,restored)
    assert model.commands==commands
    if scenario=='startup-reset-pending':
        assert struct.unpack_from('<8I',raw,64)==(0x80000010,0,0,0,0,4,1,1)
    if scenario=='success':assert struct.unpack_from('<Q',raw,56)[0]==cfg['PROBE_UFS_GPT_HASH']
    if scenario=='peer-communication-failure':
        assert struct.unpack_from('<I',raw,24)[0]==5
        assert struct.unpack_from('<I',raw,112)[0]==6
        assert struct.unpack_from('<I',raw,116)[0]==5
        assert struct.unpack_from('<I',raw,152)[0]==0x80000002
    model.verify(u,restored=bool(restored))
    assert bytes(u.mem_read(area-4096,4096))==guard and bytes(u.mem_read(area+12288,4096))==guard
    results.append({'case':scenario,'passed':True,'status':actual,'controller_restored':bool(restored),
                    'read_commands':issued,'storage_write_commands':0,'register_writes':model.events})
    print(scenario,'PASS',flush=True)
(OUT/'results.json').write_text(json.dumps({'image_sha256':report['image_sha256'],
    'ufs_driver_source_sha256':report['ufs_driver_source_sha256'],
    'actual_arm64_driver':True,'hardware_proven':False,'tests':results},indent=2)+'\n')
