"""Execute the actual cold-init ARM64 driver with strict command and DMA bounds."""
import argparse,hashlib,json,struct,subprocess,sys,re
from pathlib import Path
P=Path(__file__).resolve().parent;ROOT=P.parent
sys.path.insert(0,str(ROOT/'.tools/probe-tests'))
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_INSN
from unicorn.arm64_const import *
from checkpoint_ufs_cold_model import ColdUfsModel
ap=argparse.ArgumentParser();ap.add_argument('--revision',default='ufs-apfs-v1');ap.add_argument('--checkpoint',type=int,default=52);args=ap.parse_args()
assert re.fullmatch(r'ufs-system-(?:gpu|fb)-v[1-9][0-9]*',args.revision) or args.revision in ('ufs-cold-v6','ufs-apfs-v1','ufs-apfs-v2','ufs-apfs-v3','ufs-apfs-v4','ufs-system-v1','ufs-system-v2')
candidate=P/(f'xnu-bringup/checkpoint-{args.checkpoint}-avb-'+args.revision)
OUT=P/('storage-loader/cold-read-tests-'+(str(args.checkpoint)+'-' if args.revision.startswith('ufs-system') else '')+args.revision);OUT.mkdir(exist_ok=True)
b=json.loads((candidate/'build-verification.json').read_text());cfg=dict(b['config'])
system_image=None
if b.get('ufs_system_root'):
    # Execute the same driver with a short second disk ending in 15 blocks.
    # Exact full-size end-boundary requests are covered separately below.
    system_image=bytearray((P/'components/system.apfs').open('rb').read(3*65536-4096))
    struct.pack_into('<Q',system_image,40,len(system_image)//4096)
    h=0xcbf29ce484222325
    for byte in system_image:h=((h^byte)*0x100000001b3)&0xffffffffffffffff
    cfg.update(PROBE_UFS_SYSTEM_BYTES=len(system_image),PROBE_UFS_SYSTEM_HASH=h)
    (OUT/'checkpoint_config.h').write_text('\n'.join(f'#define {k} {v:#x}ULL' for k,v in cfg.items())+'\n')
assert hashlib.sha256((candidate/'ufs_cold_readonly.h').read_bytes()).hexdigest()==b['ufs_driver_source_sha256']
source='''#include <stdint.h>
#include "checkpoint_config.h"
static uint64_t ticks(void){uint64_t v;__asm__ volatile("mrs %0,cntvct_el0":"=r"(v));return v;}
#define URO_TICKS() ticks()
#define URO_FREQ() 24000000ULL
#define URO_RD(o) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o)))
#define URO_WR(o,v) (*(volatile uint32_t *)(PROBE_UFS_BASE+(o))=(v))
#define URO_BARRIER() __asm__ volatile("dsb sy":::"memory")
#include "ufs_cold_readonly.h"
volatile struct ucr_result result;
void test_start(void){struct ucr_result r=ucr_probe();for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&result)[i]=((uint8_t *)&r)[i];}
#if defined(PROBE_UFS_BULK_DEST)
void test_bounds(void){
 struct ucr_result r;for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&r)[i]=0;
 r.status+=ucr_request(&r,1,PROBE_UFS_BULK_LBA,0,PROBE_UFS_BULK_DEST);
 r.status+=ucr_request(&r,1,PROBE_UFS_BULK_LBA,17,PROBE_UFS_BULK_DEST);
 r.status+=ucr_request(&r,1,PROBE_UFS_BULK_LBA-1,1,PROBE_UFS_BULK_DEST);
 r.status+=ucr_request(&r,1,PROBE_UFS_BULK_LBA+PROBE_UFS_BULK_BYTES/4096-1,2,PROBE_UFS_BULK_DEST+PROBE_UFS_BULK_BYTES-4096);
 r.status+=ucr_request(&r,1,PROBE_UFS_BULK_LBA,16,PROBE_UFS_BULK_DEST+1);
 r.status+=ucr_request(&r,1,0xffffffff,16,0xfffffffffffff000ULL);
 r.status+=ucr_request(&r,2,1,1,PROBE_UFS_BULK_DEST);
 r.status+=ucr_request(&r,4,0,0,0);
#if defined(PROBE_UFS_SYSTEM_DEST)
 r.status+=ucr_request(&r,1,PROBE_UFS_SYSTEM_LBA,0,PROBE_UFS_SYSTEM_DEST);
 r.status+=ucr_request(&r,1,PROBE_UFS_SYSTEM_LBA,17,PROBE_UFS_SYSTEM_DEST);
 r.status+=ucr_request(&r,1,PROBE_UFS_SYSTEM_LBA-1,1,PROBE_UFS_SYSTEM_DEST);
 r.status+=ucr_request(&r,1,PROBE_UFS_SYSTEM_LBA+PROBE_UFS_SYSTEM_BYTES/4096-1,2,PROBE_UFS_SYSTEM_DEST+PROBE_UFS_SYSTEM_BYTES-4096);
 r.status+=ucr_request(&r,1,PROBE_UFS_SYSTEM_LBA,1,PROBE_UFS_BULK_DEST);
#endif
 for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&result)[i]=((uint8_t *)&r)[i];
}
#endif
#if defined(PROBE_UFS_SYSTEM_DEST)
void test_system_last(void){
 struct ucr_result r;for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&r)[i]=0;
 r.status=ucr_request(&r,1,PROBE_UFS_SYSTEM_LBA+(PROBE_UFS_SYSTEM_BYTES-61440)/4096,15,PROBE_UFS_SYSTEM_DEST+PROBE_UFS_SYSTEM_BYTES-61440)?0:1;
 for(unsigned i=0;i<sizeof(r);i++)((volatile uint8_t *)&result)[i]=((uint8_t *)&r)[i];
}
#endif
'''
(OUT/'test.c').write_text(source,newline='\n')
linux=lambda p:'/mnt/c/'+str(p.relative_to('C:/')).replace('\\','/')
out=linux(OUT);inc=linux(candidate)
script=f'''set -euo pipefail
clang --target=aarch64-linux-gnu -ffreestanding -nostdlib -fno-builtin -fno-stack-protector -mgeneral-regs-only -mstrict-align -Os -Wall -Wextra -Werror -I'{inc}' -c '{out}/test.c' -o '{out}/test.o'
ld.lld --image-base=0 -Ttext=0x100000 -e test_start '{out}/test.o' -o '{out}/test.elf'
nm -n '{out}/test.elf' > '{out}/symbols.txt'
'''
(OUT/'compile.sh').write_text(script,newline='\n')
subprocess.run(['wsl.exe','-d','Ubuntu','--','bash',linux(OUT/'compile.sh')],check=True,timeout=180)
symbols={l.split()[-1]:int(l.split()[0],16) for l in (OUT/'symbols.txt').read_text().splitlines() if len(l.split())==3}
scenarios={'success':(0,1,1,1),'wrong-cap':(1,1,0,0),'hce-off':(1,1,0,0),'busy':(1,1,0,0),'task-busy':(1,1,0,0),
 'hce-disable-stuck':(100,0,0,0),'hce-enable-stuck':(2,1,0,0),'uic-not-ready':(2,1,0,0),
 'uic-timeout':(2,1,0,0),'uic-error':(2,1,0,0),'link-timeout':(2,1,0,0),'link-no-device':(2,1,0,0),
 'nop-timeout':(2,1,0,1),'nop-ocs':(2,1,0,1),'nop-bad-response':(2,1,0,1),
 'read-timeout':(2,1,1,1),'read-peer-fail':(2,1,1,1),'read-bad-response':(2,1,1,1),
 'wrong-data':(3,1,1,1),'shutdown-stuck':(100,0,1,1),'restore-reg-corrupt':(100,0,1,1),
 'link-second-success':(0,1,1,1),'link-third-success':(0,1,1,1),'link-always-error':(2,1,0,0),
 'smc-unsupported':(100,0,0,0),'smc-assert-error':(2,1,0,0),'smc-release-error':(100,0,0,0),
 'query-timeout':(2,1,0,1),'query-bad-response':(2,1,0,1),'query-error':(2,1,0,1),
 'init-flag-stuck':(2,1,0,1),'init-flag-delayed':(0,1,1,1),
 'reset-attention-once':(0,1,2,1),'reset-attention-repeated':(2,1,2,1),
 'reset-attention-other-sense':(2,1,1,1),'reset-attention-bad-length':(2,1,1,1),
 'reset-attention-fatal':(2,1,1,1),'reset-attention-ocs':(2,1,1,1)}
measured=json.loads((P/'xnu-bringup/checkpoint-53-avb-ufs-snapshot/ufs-snapshot.json').read_text())
bulk_image=(candidate/'carrier-root.apfs').read_bytes() if b.get('ufs_apfs_root') else None
if bulk_image:
    assert hashlib.sha256(bulk_image).hexdigest()==b['carrier_sha256']
    scenarios.update({'bulk-timeout':(0,1,1,1),'bulk-peer-fail':(0,1,1,1),'bulk-short-read':(0,1,1,1),'bulk-corrupt-data':(0,1,1,1),'invalid-requests':(0,0,0,0)})
    if args.revision in ('ufs-apfs-v3','ufs-apfs-v4') or args.revision.startswith('ufs-system'):scenarios['bulk-silent-partial']=(0,1,1,1)
if system_image is not None:
    scenarios.update({case:(0,1,1,1) for case in ('system-timeout','system-peer-fail','system-short-read','system-corrupt-data','system-silent-partial')})
if cfg.get('PROBE_UFS_HS_G1'):
    scenarios.update({case:(0,1,1,1) for case in ('hs-capability-zero','hs-peer-error','hs-attribute-reject',
        'hs-power-command-error','hs-power-timeout','hs-power-result-zero','hs-mode-unchanged','hs-readback-gear','hs-fatal-error')})
results=[]
for case,expected in scenarios.items():
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM);u.ctl_set_cpu_model(UC_CPU_ARM64_MAX);u.mem_map(0x100000,0x100000)
    elf=(OUT/'test.elf').read_bytes();phoff=struct.unpack_from('<Q',elf,32)[0];phsize,phnum=struct.unpack_from('<HH',elf,54)
    for i in range(phnum):
        kind,flags,off,va,pa,fs,ms,alignment=struct.unpack_from('<IIQQQQQQ',elf,phoff+i*phsize)
        if kind==1 and va>=0x100000:
            assert va+ms<=0x200000
            if fs:u.mem_write(va,elf[off:off+fs])
    u.reg_write(UC_ARM64_REG_SP,0x1f0000);u.reg_write(UC_ARM64_REG_X30,0x200000)
    area=cfg['PROBE_UFS_AREA'];u.mem_map(area-4096,20480)
    guard=bytes([0xb6])*4096;u.mem_write(area-4096,guard);u.mem_write(area+12288,guard)
    model=ColdUfsModel(u,cfg,measured,case,bulk_image=bulk_image,system_image=system_image);count=[0]
    model.bind_smc(u,symbols['ucr_device_reset_smc'])
    def mrs(engine,reg,cp,user):
        if (cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)!=(3,3,14,0,2):return 0
        count[0]+=100000;engine.reg_write(reg,count[0]);engine.reg_write(UC_ARM64_REG_PC,engine.reg_read(UC_ARM64_REG_PC)+4);return 1
    u.hook_add(UC_HOOK_INSN,mrs,aux1=UC_ARM64_INS_MRS)
    u.emu_start(symbols['test_bounds' if case=='invalid-requests' else 'test_start'],0x200000,timeout=15_000_000,count=100000000)
    assert u.reg_read(UC_ARM64_REG_PC)==0x200000,case
    raw=bytes(u.mem_read(symbols['result'],264));actual=struct.unpack_from('<4I',raw)
    assert actual==expected,(case,actual,expected)
    assert model.commands==actual[2] and model.nops==actual[3]
    assert struct.unpack_from('<I',raw,160)[0]==int(case in ('reset-attention-once','reset-attention-repeated'))
    if case=='success':assert struct.unpack_from('<Q',raw,56)[0]==cfg['PROBE_UFS_GPT_HASH']
    if case in ('link-second-success','link-third-success','link-always-error','link-timeout','link-no-device'):
        assert struct.unpack_from('<I',raw,64)[0]==(2 if case=='link-second-success' else 3)
    assert model.enables<=3
    model.verify(u,safe=bool(actual[1]))
    model.verify_bulk_guards(u)
    if bulk_image:
        bulk_status,bulk_reads=struct.unpack_from('<II',raw,228)
        assert bulk_reads==model.bulk_commands
        expected_bulk=3 if case in ('bulk-corrupt-data','bulk-silent-partial') else 2 if case in ('bulk-timeout','bulk-peer-fail','bulk-short-read') else 0 if actual[0]==0 and case!='invalid-requests' else 1
        if case=='shutdown-stuck':expected_bulk=0
        if case=='restore-reg-corrupt':expected_bulk=0
        if case=='invalid-requests':expected_bulk=0;assert not model.events and not model.smc_events and not model.reset_events
        if case.startswith('hs-'):expected_bulk=4;assert model.bulk_commands==0
        assert bulk_status==expected_bulk,(case,bulk_status,expected_bulk)
        if actual[0]==0 and not case.startswith(('bulk-','hs-')) and case!='invalid-requests':
            assert bytes(u.mem_read(cfg['PROBE_UFS_BULK_DEST'],len(bulk_image)))==bulk_image
        if (args.revision in ('ufs-apfs-v3','ufs-apfs-v4') or args.revision.startswith('ufs-system')) and case=='success':
            timing=struct.unpack('<4Q',bytes(u.mem_read(symbols['result']+264,32)))
            assert all(timing) and timing[3]==24000000,timing
        if cfg.get('PROBE_UFS_HS_G1') and case=='success':
            hs=struct.unpack('<8I',bytes(u.mem_read(symbols['result']+296,32)))
            assert hs==(0,0x11,1,0x156a,4,4,2,2),hs
        if cfg.get('PROBE_WATCHDOG_BASE') and case=='success':
            wd=struct.unpack('<5I',bytes(u.mem_read(symbols['result']+368,20)))
            assert wd[:3]==(0x65,0xf808,0x80000000) and wd[3]==len(model.watchdog_writes)>0 and wd[4]==1,wd
        if system_image is not None and case!='invalid-requests':
            sr=struct.unpack('<IIQQQQ',bytes(u.mem_read(symbols['result']+328,40)))
            expected_system=3 if case in ('system-corrupt-data','system-silent-partial') else 2 if case.startswith('system-') else 0 if bulk_status==0 else 1
            assert sr[0]==expected_system and sr[1]==model.system_commands,(case,sr,expected_system)
            if expected_system==0:
                assert sr[1:4]==(3,len(system_image),cfg['PROBE_UFS_SYSTEM_HASH'])
    assert bytes(u.mem_read(area-4096,4096))==guard and bytes(u.mem_read(area+12288,4096))==guard
    results.append({'case':case,'passed':True,'status':actual[0],'handoff_safe':bool(actual[1]),'read_commands':actual[2],
        'nop_commands':actual[3],'storage_write_commands':0,'uic_commands':model.uic,'register_writes':model.events,
        'host_reset_writes':model.reset_events,'device_reset_smc':model.smc_events,'init_queries':model.queries,
        'bulk_read_commands':model.bulk_commands,'bulk_status':bulk_status if bulk_image else None,'hs_commands':model.hs_commands,
        'system_read_commands':model.system_commands,'watchdog_reload_writes':len(model.watchdog_writes)})
    print(case,'PASS',flush=True)
(OUT/'results.json').write_text(json.dumps({'image_sha256':b['image_sha256'],'ufs_driver_source_sha256':b['ufs_driver_source_sha256'],
 'actual_arm64_driver':True,'hardware_proven':False,'system_fixture_bytes':len(system_image) if system_image is not None else None,
 'system_config_scaled_for_fault_cases':system_image is not None,'tests':results},indent=2)+'\n')
