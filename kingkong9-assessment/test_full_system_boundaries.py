"""Actual ARM64 READ(10) at full-config first/middle/final addresses, including 15-block tail."""
import argparse,json,mmap,struct,subprocess,sys
from pathlib import Path
from builder_context import context_path, fixture, compile_test
P=Path(__file__).resolve().parent;ROOT=P.parent
sys.path.insert(0,str(ROOT/'.tools/probe-tests'))
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_INSN
from unicorn.arm64_const import *
from checkpoint_ufs_cold_model import ColdUfsModel
CASES=('first','middle','last-partial','last-overrun','past-end')
ap=argparse.ArgumentParser();ap.add_argument('--revision',required=True);ap.add_argument('--checkpoint',type=int,default=52)
ap.add_argument('--case',choices=CASES);args=ap.parse_args()
out=P/f'xnu-bringup/checkpoint-{args.checkpoint}-avb-{args.revision}'
out=context_path('output',out)
b=json.loads((out/'build-verification.json').read_text());cfg=b['config'];assert b['ufs_system_root']
test=out/'boundary-tests';test.mkdir(exist_ok=True)
if args.case is None:
    # Each ACCESS_COPY mapping reserves the full system size on Windows. Keep
    # Unicorn's callback cycles from retaining five mappings in one process.
    results=[]
    for name in CASES:
        assert not (test/(name+'.json')).exists(), 'Do not reuse stale boundary case results'
        subprocess.run([sys.executable,'-E',str(Path(__file__).resolve()),'--revision',args.revision,
            '--checkpoint',str(args.checkpoint),'--case',name],check=True,timeout=600)
        result=json.loads((test/(name+'.json')).read_text())
        assert result['image_sha256']==b['image_sha256'] and result['test']['case']==name and result['test']['passed']
        results.append(result['test'])
    (out/'full-system-boundary-tests.json').write_text(json.dumps({'image_sha256':b['image_sha256'],
        'actual_full_configuration':True,'preinitialized_queue_fixture':True,'isolated_case_processes':True,
        'tests':results},indent=2)+'\n')
    sys.exit(0)
source='''#include <stdint.h>
#include "checkpoint_config.h"
static uint64_t ticks(void){uint64_t v;__asm__ volatile("mrs %0,cntvct_el0":"=r"(v));return v;}
#define URO_TICKS() ticks()
#define URO_FREQ() 24000000ULL
#define URO_RD(o) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o)))
#define URO_WR(o,v) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o))=(v))
#define URO_BARRIER() __asm__ volatile("dsb sy":::"memory")
#include "ufs_cold_readonly.h"
volatile uint64_t offset;
volatile uint32_t blocks;
volatile struct ucr_result result;
void test_start(void){
 (void)&ucr_probe;
 struct ucr_result r;for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&r)[i]=0;
 r.status=ucr_request(&r,1,PROBE_UFS_SYSTEM_LBA+(uint32_t)(offset/4096),blocks,PROBE_UFS_SYSTEM_DEST+offset)?0:1;
 for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&result)[i]=((uint8_t *)&r)[i];
}
'''
(test/'test.c').write_text(source,newline='\n')
compile_test(test,out)
symbols={l.split()[-1]:int(l.split()[0],16) for l in (test/'symbols.txt').read_text().splitlines() if len(l.split())==3}
measured=json.loads(fixture('ufs.json',P/'xnu-bringup/checkpoint-53-avb-ufs-snapshot/ufs-snapshot.json').read_text())
size=cfg['PROBE_UFS_SYSTEM_BYTES'];results=[]
for name,offset,blocks,allowed in [('first',0,16,True),('middle',(size//2//65536)*65536,16,True),
    ('last-partial',size-61440,15,True),('last-overrun',size-61440,16,False),('past-end',size,1,False)]:
    if name!=args.case: continue
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM);u.ctl_set_cpu_model(UC_CPU_ARM64_MAX);u.mem_map(0x100000,0x100000)
    elf=(test/'test.elf').read_bytes();phoff=struct.unpack_from('<Q',elf,32)[0];ps,pn=struct.unpack_from('<HH',elf,54)
    for i in range(pn):
        kind,flags,off,va,pa,fs,ms,align=struct.unpack_from('<IIQQQQQQ',elf,phoff+i*ps)
        if kind==1 and va>=0x100000:
            assert va+ms<=0x200000
            if fs:u.mem_write(va,elf[off:off+fs])
    u.reg_write(UC_ARM64_REG_SP,0x1f0000);u.reg_write(UC_ARM64_REG_X30,0x200000)
    area=cfg['PROBE_UFS_AREA'];u.mem_map(area-4096,20480)
    file=context_path('system',P/'components/system.apfs').open('rb');mapped=mmap.mmap(file.fileno(),0,access=mmap.ACCESS_COPY)
    model=ColdUfsModel(u,cfg,measured,bulk_image=(out/'carrier-root.apfs').read_bytes(),system_image=mapped,preload_system=True)
    model.commands=model.nops=1;model.init_done=model.initialized=model.hs_done=True;model.uic=[None]*5
    model.bulk_commands=(cfg['PROBE_UFS_BULK_BYTES']+65535)//65536;model.system_commands=offset//65536
    model.regs.update({0x34:1,0x24:0,0x30:0x10f,0x60:1,0x80:1,0x58:0,0x78:0,0x20:0,
        0x50:area&0xffffffff,0x54:area>>32,0x70:(area+1024)&0xffffffff,0x74:(area+1024)>>32})
    u.mem_write(symbols['offset'],struct.pack('<Q',offset));u.mem_write(symbols['blocks'],struct.pack('<I',blocks))
    count=[0]
    def mrs(engine,reg,cp,user):
        if (cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)!=(3,3,14,0,2):return 0
        count[0]+=1000;engine.reg_write(reg,count[0]);engine.reg_write(UC_ARM64_REG_PC,engine.reg_read(UC_ARM64_REG_PC)+4);return 1
    u.hook_add(UC_HOOK_INSN,mrs,aux1=UC_ARM64_INS_MRS)
    u.emu_start(symbols['test_start'],0x200000,timeout=5_000_000,count=2000000)
    assert u.reg_read(UC_ARM64_REG_PC)==0x200000
    assert struct.unpack('<I',u.mem_read(symbols['result'],4))[0]==int(not allowed)
    if allowed:
        assert bytes(u.mem_read(cfg['PROBE_UFS_SYSTEM_DEST']+offset,blocks*4096))==mapped[offset:offset+blocks*4096]
        assert model.system_commands==offset//65536+1
    else:assert not model.events and model.system_commands==offset//65536
    model.verify_bulk_guards(u)
    results.append({'case':name,'passed':True,'offset':offset,'blocks':blocks,'actual_arm64_request':True})
    print(name,'PASS',flush=True)
(test/(args.case+'.json')).write_text(json.dumps({'image_sha256':b['image_sha256'],'test':results[0]},indent=2)+'\n')
