"""Execute the packaged loader AND real XNU entry in ARM64 emulation."""
import argparse,json,struct,sys,collections,re,time,hashlib,mmap
from pathlib import Path
from builder_context import context_path, fixture
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'.tools/probe-tests'))
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_CODE,UC_TLB_CPU,UC_TLB_VIRTUAL,UC_HOOK_MEM_READ_UNMAPPED,UC_HOOK_MEM_WRITE_UNMAPPED,UC_PROT_READ
from unicorn.arm64_const import *
ap=argparse.ArgumentParser(); ap.add_argument('--checkpoint',type=int,required=True)
ap.add_argument('--variant',choices=('plain','avb'),default='plain'); ap.add_argument('--revision',default='')
ap.add_argument('--case',help='Run one named case; writes a separate result, never the full-suite certification')
ap.add_argument('--list-cases',action='store_true')
ap.add_argument('--batch-id',default='')
ap.add_argument('--timeout-factor',type=int,choices=(1,2),default=1)
args=ap.parse_args()
assert re.fullmatch(r'[a-z0-9-]*',args.revision)
assert re.fullmatch(r'[a-z0-9-]*',args.batch_id)
assert not args.case or re.fullmatch(r'[a-z0-9-]+',args.case)
OUT=ROOT/f'kingkong9-assessment/xnu-bringup/checkpoint-{args.checkpoint}{"-avb" if args.variant=="avb" else ""}{"-"+args.revision if args.revision else ""}'
OUT=context_path('output',OUT)
report=json.loads((OUT/'build-verification.json').read_text()); cfg=report['config']
blob=(OUT/'uncompressed.bin').read_bytes(); base=report['loader_base']
span=report['loaded_reservation_bytes']; kernel_len,stub=struct.unpack_from('<QQ',blob,40)
expected_android=blob[0x40000:0x40000+kernel_len]
results=[]
listed_cases=[]
apfs_symbols={}
sparse_gpu_selftests=False
display_tunable_symbols={}
if report.get('ufs_apfs_root'):
    kernel=context_path('kernel',ROOT/'kingkong9-assessment/components/xnu-arm64.experimental.macho').read_bytes()
    if hashlib.sha256(kernel).hexdigest()!=report['xnu_sha256']:
        assert re.fullmatch(r'[0-9a-f]{64}',report['xnu_sha256'])
        kernel=(ROOT/'kingkong9-assessment/components/kernel-history'/(report['xnu_sha256']+'.macho')).read_bytes()
    assert hashlib.sha256(kernel).hexdigest()==report['xnu_sha256']
    p=32
    for _ in range(struct.unpack_from('<I',kernel,16)[0]):
        cmd,size=struct.unpack_from('<II',kernel,p)
        if cmd==2:so,ns,st,ss=struct.unpack_from('<IIII',kernel,p+8)
        p+=size
    for i in range(ns):
        ix,typ,sect,desc,value=struct.unpack_from('<IBBHQ',kernel,so+i*16)
        name=kernel[st+ix:kernel.index(0,st+ix)].decode()
        if name=='_kk9_sparse_jobs':sparse_gpu_selftests=True
        if name in ('_apfs_mountroot','_mockfs_mountroot'):apfs_symbols[name]=value
        if name in ('__ZL7gFilter','__ZL10gRefreshHz','__ZL8gThreads'):display_tunable_symbols[name]=value
    assert len(apfs_symbols)==2
def run(name,el=1,corrupt=False,freq=24_000_000,gic_reject=False,bad_framebuffer=False,split_eoi=True,missing_timer=False,bad_bulk=False,gpu_pmic_scenario='success',gpu_power_scenario='success',gpu_job_scenario='success'):
    listed_cases.append(name)
    if args.list_cases or (args.case and args.case!=name):return
    uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    # A72 lacks ARMv8.1 PAN used by XNU; the phone's A55/A76 implement it.
    if args.checkpoint>=17: uc.ctl_set_cpu_model(UC_CPU_ARM64_MAX)
    uc.ctl_set_tlb_mode(UC_TLB_CPU)
    input_blob=blob
    if report.get('wifi_firmware_copy') and gpu_job_scenario=='bad-source':
        input_blob=bytearray(blob)
        at=report['payload_offset']+cfg['XNU_PAYLOAD_OFFSET']+cfg['PROBE_WIFI_FW_SOURCE']-cfg['XNU_FLAT_DEST']
        input_blob[at]^=1
        input_blob=bytes(input_blob)
    uc.mem_map(base,span); uc.mem_write(base,input_blob)
    uc.mem_map(cfg['XNU_FLAT_DEST'],cfg['XNU_FLAT_SIZE'])
    keys_model=None
    if report.get('native_buttons_mode'):
        from checkpoint_keys_model import KeysModel
        keys_model=KeysModel(uc,pwrap=not report.get('gpu_power_cycle'))
    ft_model=None
    if report.get('native_ft_id_probe'):
        from checkpoint_ft_model import FtModel
        ft_model=FtModel(uc,touch=report.get('native_ft_touch',False),reset_release=report.get('native_ft_reset_release',False))
    gic=None
    if args.checkpoint>=21:
        from checkpoint_gic_model import InitGic
        measured=json.loads(fixture('gic.json',ROOT/'kingkong9-assessment/xnu-bringup/checkpoint-20-avb-gic-capture/gic-snapshot.json').read_text())
        assert measured['complete'] and measured['read_only']
        if args.checkpoint>=27:
            from checkpoint_timer_model import PollTimerGic
            gic=PollTimerGic(uc,cfg,measured['registers'],split=split_eoi,missing=missing_timer,irq=args.checkpoint in (28,29,51,52,53,54))
            # Keep timer callbacks from consuming their own synthetic interval.
            # A 300-second deadline must not speed each counter read up 60x:
            # that starves the bootstrap thread behind repeated watchdog calls.
            if args.checkpoint==54:gic.counter_step=2000*min(report.get('timed_runtime_seconds',5),20)
            # A 20 ms input poll requires finer simulated counter increments;
            # otherwise the time spent reading the counter invents starvation.
            if keys_model or ft_model:gic.counter_step=2000
        else:
            gic=InitGic(uc,cfg,measured['registers'])
        if gic_reject:
            gic.sys[(3,0,12,12,5)]=0
            gic.sys_before=dict(gic.sys)
    elif 'PROBE_GICD' in cfg:
        # Synthetic read-only register fixture, not a working GIC model.
        # Any guest write to these measured MMIO ranges must fault.
        uc.mem_map(cfg['PROBE_GICD'],cfg['PROBE_GICD_SIZE'],UC_PROT_READ)
        uc.mem_map(cfg['PROBE_GICR'],cfg['PROBE_GICR_SIZE'],UC_PROT_READ)
        uc.mem_write(cfg['PROBE_GICD']+4,struct.pack('<I',15))
    gpu_reads=[];gpu_values={}
    if report.get('gpu_power_register_snapshot_only'):
        from unicorn import UC_HOOK_MEM_READ
        for key,offsets in (
            ('PROBE_GPU_SPM',(0x16c,0x170,0x308,0x30c,0x310,0x314)),
            ('PROBE_GPU_INFRA',(0x220,0x228,0x250,0x258,0x710,0x724)),
            ('PROBE_GPU_PLL',(0x268,0x26c,0x270,0x274))):
            address=cfg[key];uc.mem_map(address,4096,UC_PROT_READ)
            for off in offsets:
                gpu_values[address+off]=0x5a000000|off
                uc.mem_write(address+off,struct.pack('<I',gpu_values[address+off]))
            def gpu_read(engine,access,address,size,value,user):
                assert size==4 and address in gpu_values, ('Unexpected GPU power read',hex(address),size)
                gpu_reads.append(address)
            uc.hook_add(UC_HOOK_MEM_READ,gpu_read,begin=address,end=address+4095)
    extra_ram=set()
    gpu_pmic=None
    wifi_state=None
    wifi_supplies=None
    wifi_power=None
    wifi_firmware=None
    wifi_mcu=None
    gpu_power=None
    gpu_jobs=None
    if report.get('gpu_jobs'):
        from checkpoint_gpu_jobs_model import GpuJobsModel
        address=int(re.search(r'^([0-9a-f]+)\s+\w\s+kg_job_ram$',(OUT/'loader-symbols.txt').read_text(),re.M)[1],16)
        assert base<=address and address+16384<=base+0x40000 and address%4096==0
        gpu_jobs=GpuJobsModel(uc,address,gpu_job_scenario)
    elif report.get('gpu_xnu'):
        from checkpoint_gpu_jobs_model import GpuJobsModel
        gpu_jobs=GpuJobsModel(uc,0,'xnu' if args.checkpoint==54 else 'handoff',sparse_tests=sparse_gpu_selftests)
    if report.get('gpu_power_cycle'):
        from checkpoint_gpu_power_model import GpuPowerModel
        gpu_power=GpuPowerModel(uc,gpu_power_scenario,jobs=gpu_jobs,keys=keys_model)
    if report.get('gpu_pmic_read_only_snapshot'):
        from checkpoint_gpu_pmic_model import GpuPmicModel
        gpu_pmic=GpuPmicModel(uc,gpu_pmic_scenario)
    if report.get('wifi_state_read_only_snapshot'):
        from checkpoint_wifi_state_model import WifiStateModel
        wifi_state=WifiStateModel(uc,gpu_pmic_scenario)
    if report.get('wifi_supply_cycle'):
        if report.get('wifi_power_cycle'):
            if report.get('wifi_mcu_start'):
                if report.get('wifi_btif_query'):
                    from checkpoint_wifi_btif_model import WifiBtifModel
                    init_options={}
                    if report.get('wifi_wmt_init'):
                        from checkpoint_wifi_init_model import WifiInitModel
                        btif_class=WifiInitModel
                        init_options['init_plan']=json.loads((OUT/'wifi-wmt-init-plan.json').read_text())
                        init_options['extended']=bool(report.get('wifi_wmt_extended'))
                        if report.get('wifi_wlan_state'):
                            from checkpoint_wifi_wlan_state_model import WifiWlanStateModel
                            btif_class=WifiWlanStateModel
                            init_options['wlan_scenario']=gpu_job_scenario[5:] if gpu_job_scenario.startswith('wlan-') else 'success'
                            if report.get('wifi_wlan_rom'):
                                from checkpoint_wifi_wlan_rom_model import WifiWlanRomModel
                                btif_class=WifiWlanRomModel
                                init_options['rom_scenario']=gpu_job_scenario[9:] if gpu_job_scenario.startswith('wlan-rom-') else 'success'
                                if gpu_job_scenario.startswith('wlan-rom-'):init_options['wlan_scenario']='success'
                                if report.get('wifi_wlan_download'):
                                    from checkpoint_wifi_wlan_download_model import WifiWlanDownloadModel
                                    btif_class=WifiWlanDownloadModel
                                    init_options.update(download_source=cfg['PROBE_WIFI_DL_SOURCE'],
                                        download_payload=(OUT/'wifi-wlan-download-payload.bin').read_bytes(),
                                        download_scenario=gpu_job_scenario[14:] if gpu_job_scenario.startswith('wlan-download-') else 'success')
                                    if gpu_job_scenario.startswith('wlan-download-'):init_options['wlan_scenario']='success'
                                    if report.get('wifi_wlan_capability'):
                                        from checkpoint_wifi_capability_model import WifiCapabilityModel
                                        btif_class=WifiCapabilityModel
                                        if report.get('wifi_wlan_listen'):
                                            from checkpoint_wifi_listen_model import WifiListenModel
                                            btif_class=WifiListenModel
                                            if gpu_job_scenario.startswith('wlan-listen-'):
                                                init_options.update(wlan_scenario='success',listen_scenario=gpu_job_scenario[12:])
                                        if gpu_job_scenario.startswith('wlan-cap-'):
                                            init_options.update(wlan_scenario='success',cap_scenario=gpu_job_scenario[9:])
                    elif report.get('wifi_stp_full'):
                        from checkpoint_wifi_stp_model import WifiStpModel
                        btif_class=WifiStpModel
                    else:btif_class=WifiBtifModel
                    wifi_mcu=wifi_power=wifi_supplies=btif_class(uc,gpu_pmic_scenario,gpu_power_scenario,
                        gpu_job_scenario[4:] if gpu_job_scenario.startswith('mcu-') else 'success',
                        gpu_job_scenario[5:] if gpu_job_scenario.startswith('btif-') else 'success',**init_options)
                else:
                    from checkpoint_wifi_mcu_model import WifiMcuModel
                    wifi_mcu=wifi_power=wifi_supplies=WifiMcuModel(uc,gpu_pmic_scenario,gpu_power_scenario,gpu_job_scenario[4:] if gpu_job_scenario.startswith('mcu-') else 'success')
            else:
                from checkpoint_wifi_power_model import WifiPowerModel
                wifi_power=wifi_supplies=WifiPowerModel(uc,gpu_pmic_scenario,gpu_power_scenario)
        else:
            from checkpoint_wifi_supplies_model import WifiSuppliesModel
            wifi_supplies=WifiSuppliesModel(uc,gpu_pmic_scenario)
    if report.get('wifi_firmware_copy'):
        from checkpoint_wifi_firmware_model import WifiFirmwareModel
        wifi_firmware=WifiFirmwareModel(uc,cfg,json.loads((OUT/'wifi-firmware-plan.json').read_text()),wifi_power,gpu_job_scenario if gpu_job_scenario.startswith('bad-') else 'success')
    ufs_reads=[];ufs_model=None
    if 'PROBE_UFS_COLD_READ' in cfg:
        from checkpoint_ufs_cold_model import ColdUfsModel
        system_file=None;system_map=None
        if report.get('ufs_system_root'):
            system_file=context_path('system',ROOT/'kingkong9-assessment/components/system.apfs').open('rb')
            system_map=mmap.mmap(system_file.fileno(),0,access=mmap.ACCESS_COPY)
        ufs_model=ColdUfsModel(uc,cfg,json.loads(fixture('ufs.json',ROOT/'kingkong9-assessment/xnu-bringup/checkpoint-53-avb-ufs-snapshot/ufs-snapshot.json').read_text()),
            scenario=bad_bulk if isinstance(bad_bulk,str) else 'bulk-corrupt-data' if bad_bulk else 'success',
            bulk_image=(OUT/'carrier-root.apfs').read_bytes() if report.get('ufs_apfs_root') else None,
            system_image=system_map,preload_system=bool(system_map),map_reset=not bool(gpu_power))
        if gpu_power:gpu_power.ufs=ufs_model
        if report.get('ufs_apfs_root'):
            extra_ram.update(range(cfg['PROBE_UFS_BULK_DEST']-4096,cfg['PROBE_UFS_BULK_DEST']+cfg['PROBE_UFS_BULK_BYTES']+4096,4096))
        if system_map:extra_ram.update(range(cfg['PROBE_UFS_SYSTEM_DEST']-4096,cfg['PROBE_UFS_SYSTEM_DEST']+cfg['PROBE_UFS_SYSTEM_BYTES']+4096,4096))
        if 'PROBE_UFS_RESET_SMC' in cfg:
            loader_symbols={line.split()[-1]:int(line.split()[0],16) for line in (OUT/'loader-symbols.txt').read_text().splitlines() if len(line.split())>=3}
            ufs_model.bind_smc(uc,loader_symbols['ucr_device_reset_smc'])
            if system_map:ufs_model.bind_preloaded_system(uc,loader_symbols['ucr_load_image'])
    elif 'PROBE_UFS_READ' in cfg:
        from checkpoint_ufs_model import UfsReadModel
        ufs_model=UfsReadModel(uc,cfg,json.loads(fixture('ufs.json',ROOT/'kingkong9-assessment/xnu-bringup/checkpoint-53-avb-ufs-snapshot/ufs-snapshot.json').read_text()))
    elif 'PROBE_UFS_BASE' in cfg:
        from unicorn import UC_HOOK_MEM_READ
        ufs_base=cfg['PROBE_UFS_BASE']
        # Synthetic state values, never claimed as measurements. Any write faults.
        ufs_values={o:(0xa5000000|o) for o in (0,8,0x10,0x14,0x18,0x20,0x24,0x30,0x34,0x4c,0x50,0x54,0x58,0x60,0x70,0x74,0x78,0x80)}
        ufs_standard_offsets=list(ufs_values)
        if 'PROBE_UFS_UIC_DIAGNOSTIC' in cfg:
            ufs_values.update({o:0x80000000|o for o in range(0x38,0x4c,4)})
        uc.mem_map(ufs_base,0x3000,UC_PROT_READ)
        for off,value in ufs_values.items():uc.mem_write(ufs_base+off,struct.pack('<I',value))
        def ufs_read(engine,access,address,size,value,user):
            assert size==4 and address-ufs_base in ufs_values, ('Unexpected UFS register read',hex(address),size)
            ufs_reads.append(address-ufs_base)
        uc.hook_add(UC_HOOK_MEM_READ,ufs_read,begin=ufs_base,end=ufs_base+0x2fff)
    if 'PROBE_OVL0' in cfg:
        # This stage reads display configuration only. Guest writes must fault.
        for key in ('PROBE_OVL0','PROBE_OVL1'):
            uc.mem_map(cfg[key],4096,UC_PROT_READ)
        if 'PROBE_FB_BASE' in cfg:
            display=json.loads(fixture('display.json',ROOT/'kingkong9-assessment/xnu-bringup/checkpoint-21-avb-display-read/display-snapshot.json').read_text())
            for r in display['registers']:
                uc.mem_write(r['base']+r['offset'],struct.pack('<I',r['value']))
            if bad_framebuffer: uc.mem_write(cfg['PROBE_FB_OVL']+0x64,struct.pack('<I',16))
    frame_shown=[]
    if 'PROBE_FB_BASE' in cfg:
        frame_base=cfg['PROBE_FB_BASE']; frame_size=cfg.get('PROBE_XNU_FB_BYTES',cfg['PROBE_FB_PITCH']*cfg['PROBE_FB_ROWS'])
        frame_size=(frame_size+16383)&~16383 if report.get('xnu_framebuffer') else frame_size
        assert frame_size%4096==0 and frame_base%4096==0
        frame_guard=frame_base-4096; guard_size=frame_size+8192
        uc.mem_map(frame_guard,guard_size)
        frame_before=struct.pack('<I',0xffc08040)*(guard_size//4)
        uc.mem_write(frame_guard,frame_before)
        syms={line.split()[-1]:int(line.split()[0],16) for line in (OUT/'loader-symbols.txt').read_text().splitlines() if len(line.split())>=3}
        def screen_hook(engine,addr,size,user):
            from PIL import Image
            pixels=bytes(engine.mem_read(frame_base,frame_size))
            # Capture what the ARM64 renderer actually wrote, before restoration.
            preview=Image.frombytes('RGBA',(cfg['PROBE_FB_WIDTH'],cfg['PROBE_FB_ROWS']),pixels,'raw','BGRA',cfg['PROBE_FB_PITCH'])
            preview.convert('RGB').save(OUT/(name+'-framebuffer.png'))
            assert pixels.count(b'\xff\xff\xff\xff')>1000, 'No visible font pixels'
            frame_shown.append(True)
        uc.hook_add(UC_HOOK_CODE,screen_hook,begin=syms['probe_console_wait'],end=syms['probe_console_wait'])
        if report.get('xnu_framebuffer'):
            def capture_xnu_screen(engine,addr,size,user):
                from PIL import Image
                pixels=bytes(engine.mem_read(frame_base,cfg['PROBE_XNU_FB_BYTES']))
                Image.frombytes('RGBA',(cfg['PROBE_FB_WIDTH'],cfg['PROBE_XNU_FB_HEIGHT']),pixels,'raw','BGRA',cfg['PROBE_FB_PITCH']).convert('RGB').save(OUT/(name+'-xnu-screen.png'))
            uc.hook_add(UC_HOOK_CODE,capture_xnu_screen,begin=syms['probe_returned'],end=syms['probe_returned'])
    def allocate_ram(engine,access,address,size,value,user):
        # Model only the checked physical RAM window; never invent MMIO devices.
        ram_start=cfg['XNU_PHYS_BASE']; ram_end=ram_start+cfg['XNU_MEMORY_SIZE']
        if not (ram_start<=address and address+size<=ram_end):
            print('Rejected unmapped access',hex(address),size,flush=True)
            return False
        # Map RAM in 2 MiB batches. Mapping each new 4 KiB page invalidates
        # Unicorn's translations and makes Mach's page-array initialization
        # progressively slower. These remain inside the exact checked window.
        first=max(address&~0x1fffff,ram_start)
        end=min((address+size+0x1fffff)&~0x1fffff,ram_end)
        flat_start=cfg['XNU_FLAT_DEST']; flat_end=flat_start+cfg['XNU_FLAT_SIZE']
        if address<flat_start: end=min(end,flat_start)
        elif address>=flat_end: first=max(first,flat_end)
        else: raise AssertionError('Fault inside already mapped XNU payload')
        pending=None
        for page in range(first,end+4096,4096):
            fresh=page<end and page not in extra_ram
            if fresh and pending is None: pending=page
            if not fresh and pending is not None:
                engine.mem_map(pending,page-pending)
                extra_ram.update(range(pending,page,4096)); pending=None
        return True
    if args.checkpoint>=17:
        uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED|UC_HOOK_MEM_WRITE_UNMAPPED,allocate_ram)
    console=cfg['PROBE_CONSOLE']; uc.mem_map(console,cfg['PROBE_CONSOLE_SIZE'])
    dtb=0x60000000; uc.mem_map(dtb,4096)
    fdt=struct.pack('>II',0xd00dfeed,40)+bytes(32); uc.mem_write(dtb,fdt)
    uc.reg_write(UC_ARM64_REG_PSTATE,0x3c5 if el==1 else 0x3c9)
    uc.cpr_write(3,4,1,1,0,1<<31) # EL1 runs AArch64, as on the phone.
    uc.cpr_write(3,6,1,1,0,(1<<10)|1) # Non-secure AArch64 lower ELs.
    uc.cpr_write(3,3,14,0,0,freq) # Synthetic timer frequency, never flashed.
    uc.cpr_write(3,0 if el==1 else 4,1,0,0,0)
    timer_state={(3,3,14,3,1):2,(3,3,14,3,2):0x7fffffff12345678,
                 (3,3,14,2,1):2,(3,3,14,2,2):0x7fffffff23456789,(3,0,14,1,0):0x303}
    for reg,value in timer_state.items(): uc.cpr_write(*reg,value)
    timer_state={reg:uc.cpr_read(*reg) for reg in timer_state}
    uc.reg_write(UC_ARM64_REG_X0,dtb)
    if corrupt:
        pos=stub+cfg['XNU_PAYLOAD_OFFSET']+cfg['XNU_STUB_SLOT']-cfg['XNU_FLAT_DEST']
        uc.mem_write(base+pos,b'BADMAGIC')
    entries=[]; xnu=[]; irq_handlers=[]; clock_handlers=[]
    apfs_mounts=[];mockfs_mounts=[]
    if apfs_symbols:
        def apfs_entry(engine,addr,size,user):
            ret=engine.reg_read(UC_ARM64_REG_X30)
            record={'entered':True,'return':None};apfs_mounts.append(record)
            def returned(e,a,s,u):
                record['return']=e.reg_read(UC_ARM64_REG_X0)
                e.hook_del(handle[0])
            handle=[engine.hook_add(UC_HOOK_CODE,returned,begin=ret,end=ret)]
        uc.hook_add(UC_HOOK_CODE,apfs_entry,begin=apfs_symbols['_apfs_mountroot'],end=apfs_symbols['_apfs_mountroot'])
        uc.hook_add(UC_HOOK_CODE,lambda e,a,s,u:mockfs_mounts.append(a),begin=apfs_symbols['_mockfs_mountroot'],end=apfs_symbols['_mockfs_mountroot'])
    faults=None
    if args.checkpoint in (52,53,54):
        from checkpoint_fault_model import TranslationFaults
        faults=TranslationFaults()
    userspace=None
    if args.checkpoint in (53,54):
        from checkpoint_fault_model import UserExceptions
        userspace=UserExceptions(uc,faults)
    if args.checkpoint in (28,29,51,52,53,54):
        irq_address=report['kernel_symbols']['_sleh_irq']
        uc.hook_add(UC_HOOK_CODE,lambda engine,addr,size,user:irq_handlers.append(addr),begin=irq_address,end=irq_address)
    if args.checkpoint in (29,51,52,53,54):
        clock_address=report['kernel_symbols']['_rtclock_intr']
        uc.hook_add(UC_HOOK_CODE,lambda engine,addr,size,user:clock_handlers.append(addr),begin=clock_address,end=clock_address)
    recent=collections.deque(maxlen=16)
    uc.hook_add(UC_HOOK_CODE,lambda engine,addr,size,user:recent.append(addr),begin=cfg['XNU_ENTRY'],end=cfg['XNU_ENTRY']+0x4000)
    def return_hook(engine,addr,size,user):
        entries.append(addr)
        if len(entries)==2: engine.emu_stop()
    uc.hook_add(UC_HOOK_CODE,return_hook,begin=base,end=base)
    uc.hook_add(UC_HOOK_CODE,lambda engine,addr,size,user:xnu.append(addr),begin=cfg['XNU_ENTRY'],end=cfg['XNU_ENTRY'])
    if report.get('ufs_apfs_root'):
        uc.hook_add(UC_HOOK_CODE,lambda engine,addr,size,user:ufs_model.verify_bulk_guards(engine),begin=cfg['XNU_ENTRY'],end=cfg['XNU_ENTRY'])
    synthetic_elapsed_jump=0
    synthetic_watchdog_advance=0
    try:
        if args.checkpoint>=22:
            deadline=time.monotonic()+(300 if args.checkpoint==54 else 120)
            for part in range(16384 if args.checkpoint==54 else 128 if args.checkpoint in (51,52,53) else 8):
                if time.monotonic()>=deadline: break
                try:
                    uc.emu_start(base if part==0 else uc.reg_read(UC_ARM64_REG_PC),base+span,timeout=15_000_000,count=60_000_000)
                except Exception as error:
                    from unicorn import UcError,UC_ERR_EXCEPTION
                    if isinstance(error,UcError) and error.errno==UC_ERR_EXCEPTION and faults and faults.deliver(uc):
                        (OUT/(name+'-translation-faults.json')).write_text(json.dumps(faults.events,indent=2)+'\n')
                        continue
                    raise
                if userspace and userspace.deliver(uc):
                    # This suite validates the loader's boot/return contract,
                    # not five minutes of Apple's userspace. Once real helper
                    # init and repeated watchdog callbacks have executed, move
                    # the modeled clock past the deadline. Real XNU takes the
                    # IRQ, runs the return callback and restores the hardware.
                    # Five elapsed minutes and GUI startup need the phone test.
                    if (report.get('timed_runtime_seconds',5)>20 or ft_model) and not synthetic_elapsed_jump:
                        syms=report['kernel_symbols']
                        physical=lambda va:cfg['XNU_PHYS_BASE']+va-cfg['XNU_VIRT_BASE']
                        n=struct.unpack('<I',uc.mem_read(physical(syms['_loader_log_len']),4))[0]
                        progress=bytes(uc.mem_read(physical(syms['_loader_log']),min(n,262144)))
                        pets=[int(v) for v in re.findall(rb'KINGKONG9 watchdog: reloads=(\d+)',progress)]
                        helper_started=b'=== init: process 1, started as /hakios/sbin/init ===' in progress
                        # Input polling needs a fine counter step. Advance the
                        # fixture clock explicitly after a real key transaction
                        # instead of speeding every counter read and starving
                        # the thread-call worker. The watchdog callback and the
                        # eventual return still run as real guest instructions.
                        input_ready=(not keys_model or keys_model.transactions) and (not ft_model or (ft_model.id_reads==1 and (not ft_model.touch or ft_model.report_frames>=4)))
                        if report.get('timed_runtime_seconds',5)>20 and (keys_model or ft_model) and helper_started and input_ready and not synthetic_watchdog_advance:
                            synthetic_watchdog_advance=5
                            gic.counter+=5*freq
                        watchdog_ready=report.get('timed_runtime_seconds',5)<=20 or (pets and max(pets)>=2)
                        if helper_started and watchdog_ready and input_ready:
                            synthetic_elapsed_jump=report['timed_runtime_seconds']
                            gic.counter+=synthetic_elapsed_jump*freq
                    if part%64==0:
                        (OUT/(name+'-userspace-syscalls.json')).write_text(json.dumps(userspace.events,indent=2)+'\n')
                        (OUT/(name+'-translation-faults.json')).write_text(json.dumps(faults.events,indent=2)+'\n')
                    continue
                if args.checkpoint in (28,29,51,52,53,54) and gic.deliver_queued_irq(uc): continue
                if len(entries)==2: break
                print('Bootstrap progress',part+1,hex(uc.reg_read(UC_ARM64_REG_PC)),
                      'RAM pages',len(extra_ram),'x20',hex(uc.reg_read(UC_ARM64_REG_X20)),flush=True)
        else:
            # WMT initialization adds ten framed transactions and their raw
            # diagnostics before the unchanged XNU entry. The previous budget
            # expired inside XNU bzero, after initialization/rollback completed.
            # Keep a bounded budget and all return/state assertions below.
            uc.emu_start(base,base+span,timeout=(90_000_000 if report.get('wifi_wmt_init') else 55_000_000)*args.timeout_factor,
                count=250_000_000 if report.get('wifi_wmt_init') else 180_000_000 if 'PROBE_FB_BASE' in cfg or wifi_firmware else 60_000_000)
    except Exception:
        print('Stopped at PC',hex(uc.reg_read(UC_ARM64_REG_PC)))
        if args.checkpoint in (28,29,51,52,53,54):
            print('IRQ handler visits',len(irq_handlers),flush=True)
            (OUT/'emulator-irq-failure-events.json').write_text(json.dumps(gic.events,indent=2)+'\n')
        try:
            physical=lambda va:cfg['XNU_PHYS_BASE']+va-cfg['XNU_VIRT_BASE']
            syms=report['kernel_symbols']
            n=struct.unpack('<I',uc.mem_read(physical(syms['_loader_log_len']),4))[0]
            progress=bytes(uc.mem_read(physical(syms['_loader_log']),min(n,262144))).decode(errors='replace')
            (OUT/'emulator-kernel-progress.log').write_text(progress)
            print('Kernel progress before exception:\n'+progress[-6000:],flush=True)
        except Exception as diagnostic: print('Progress read failed',diagnostic,flush=True)
        print('Recent PCs',[hex(x) for x in recent])
        print('Data registers',{f'x{i}':hex(uc.reg_read(globals()[f'UC_ARM64_REG_X{i}'])) for i in range(8)})
        regs={name:uc.cpr_read(*spec) for name,spec in {
            'TCR_EL1':(3,0,2,0,2),'TTBR0_EL1':(3,0,2,0,0),'TTBR1_EL1':(3,0,2,0,1),
            'SCTLR_EL1':(3,0,1,0,0),'MAIR_EL1':(3,0,10,2,0),'HCR_EL2':(3,4,1,1,0),
            'ESR_EL1':(3,0,5,2,0),'FAR_EL1':(3,0,6,0,0)}.items()}
        print({k:hex(v) for k,v in regs.items()})
        address=uc.reg_read(UC_ARM64_REG_PC)
        table=regs['TTBR1_EL1' if address>>63 else 'TTBR0_EL1'] & 0x0000fffffffff000
        walk=[]
        for shift in (30,21,12):
            bits=64-((regs['TCR_EL1']>>(16 if address>>63 else 0))&63)
            index=(address>>shift)&((1<<(bits-shift))-1 if shift==30 else 511)
            try: descriptor=struct.unpack('<Q',uc.mem_read(table+index*8,8))[0]
            except Exception: break
            walk.append({'shift':shift,'table':hex(table),'index':index,'descriptor':hex(descriptor)})
            if descriptor&3 != 3: break
            table=descriptor&0x0000fffffffff000
        print('identity walk',walk)
        uc.ctl_set_tlb_mode(UC_TLB_VIRTUAL)
        uc.mem_write(base+0x20000,struct.pack('<II',0xd5087800,0xd5387401))
        uc.reg_write(UC_ARM64_REG_X0,address)
        try:
            uc.emu_start(base+0x20000,base+0x20008,count=2)
            print('AT S1E1R PAR',hex(uc.reg_read(UC_ARM64_REG_X1)))
        except Exception as diagnostic: print('AT failed',str(diagnostic))
        (OUT/'emulator-page-walk.json').write_text(json.dumps(walk,indent=2)+'\n')
        (OUT/'emulator-exception-registers.json').write_text(json.dumps(regs,indent=2)+'\n')
        size=struct.unpack('<I',uc.mem_read(console+8,4))[0]
        print(bytes(uc.mem_read(console+12,min(size,4096))).decode(errors='replace'))
        raise
    if userspace:
        (OUT/(name+'-userspace-syscalls.json')).write_text(json.dumps(userspace.events,indent=2)+'\n')
        (OUT/(name+'-translation-faults.json')).write_text(json.dumps(faults.events,indent=2)+'\n')
    size=struct.unpack('<I',uc.mem_read(console+8,4))[0]
    log=bytes(uc.mem_read(console+12,size)).decode()
    (OUT/(name+'.log')).write_text(log)
    if ufs_model:
        ufs_model.verify(uc)
        expected_commands=int(el==1 and bool(freq))
        assert ufs_model.commands==expected_commands
        if report.get('ufs_apfs_root'):assert ufs_model.bulk_commands==(0 if isinstance(bad_bulk,str) and bad_bulk.startswith('hs-') else ((cfg['PROBE_UFS_BULK_BYTES']+65535)//65536)*expected_commands)
        if expected_commands:
            if 'PROBE_UFS_COLD_READ' in cfg:
                assert f'UFS cold read: status=0x0000000000000000 handoff_safe=0x0000000000000001 reads=0x0000000000000001 nops=0x0000000000000001 hash=0x{cfg["PROBE_UFS_GPT_HASH"]:016x}' in log
            else:
                assert f'UFS native GPT read: status=0x0000000000000000 restored=0x0000000000000001 commands=0x0000000000000001 hash=0x{cfg["PROBE_UFS_GPT_HASH"]:016x}' in log
    elif 'PROBE_UFS_BASE' in cfg:
        expected_ufs=el==1 and bool(freq)
        expected_reads=list(ufs_values)
        if 'PROBE_UFS_UIC_DIAGNOSTIC' in cfg:expected_reads.append(0x20)
        assert ufs_reads==(expected_reads if expected_ufs else [])
        for off in (ufs_standard_offsets if expected_ufs else []):
            assert f'UFS base=0x{ufs_base:016x} offset=0x{off:016x} value=0x{ufs_values[off]:016x}' in log
        if expected_ufs and 'PROBE_UFS_UIC_DIAGNOSTIC' in cfg:
            for off in range(0x38,0x4c,4):
                assert f'UFS UIC diagnostic: offset=0x{off:016x} value=0x{ufs_values[off]:016x}' in log
            assert f'UFS UIC diagnostic: status_after=0x{ufs_values[0x20]:016x}' in log
    if len(entries)!=2:
        syms=report['kernel_symbols']
        physical=lambda va:cfg['XNU_PHYS_BASE']+va-cfg['XNU_VIRT_BASE']
        try:
            n=struct.unpack('<I',uc.mem_read(physical(syms['_loader_log_len']),4))[0]
            progress=bytes(uc.mem_read(physical(syms['_loader_log']),min(n,262144))).decode(errors='replace')
            (OUT/'emulator-kernel-progress.log').write_text(progress)
            print('Kernel progress before timeout:\n'+progress[-5000:],flush=True)
        except Exception as diagnostic: print('Progress read failed',diagnostic,flush=True)
        (OUT/'emulator-timeout-state.json').write_text(json.dumps({'pc':uc.reg_read(UC_ARM64_REG_PC),
            'extra_ram_pages':len(extra_ram),'registers':{f'x{i}':uc.reg_read(globals()[f'UC_ARM64_REG_X{i}']) for i in range(29)},
            'esr':uc.cpr_read(3,0,5,2,0),'far':uc.cpr_read(3,0,6,0,0)},indent=2)+'\n')
    assert len(entries)==2,(name,hex(uc.reg_read(UC_ARM64_REG_PC)),log)
    assert bytes(uc.mem_read(base,kernel_len))==expected_android
    assert uc.reg_read(UC_ARM64_REG_X0)==dtb
    assert all(uc.reg_read(r)==0 for r in (UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3))
    assert bytes(uc.mem_read(dtb,40))==fdt
    timer_after={reg:uc.cpr_read(*reg) for reg in timer_state}
    if gic:
        (OUT/(name+'-gic-accesses.json')).write_text(json.dumps(gic.events,indent=2)+'\n')
        if args.checkpoint>=27 and not xnu:
            InitGic.verify_restored(gic)
            assert gic.acks==0
        else:
            gic.verify_restored()
    assert timer_after==timer_state, ('Timer state not restored',timer_state,timer_after)
    if 'PROBE_FB_BASE' in cfg:
        assert bytes(uc.mem_read(frame_guard,guard_size))==frame_before, 'Framebuffer pixels/guards not restored'
        expected_draw=el==1 and not corrupt and freq and not gic_reject and not bad_framebuffer and not bad_bulk
        assert bool(frame_shown)==bool(expected_draw)
        if expected_draw: assert 'Framebuffer pixels restored and verified' in log
        if bad_framebuffer: assert ('Framebuffer state changed; XNU display declined' if report.get('xnu_framebuffer') else 'Framebuffer state changed; console declined') in log
        if report.get('xnu_framebuffer') and xnu:
            assert 'Full framebuffer restored and verified' in log
            assert 'no usable boot framebuffer' not in log
    if el==1 and not corrupt and freq and not gic_reject and not bad_bulk and not (bad_framebuffer and report.get('xnu_framebuffer')) and not (report.get('gpu_xnu') and gpu_power_scenario!='success'):
        assert len(xnu)==1
        reason=0 if args.checkpoint==54 else 3 if missing_timer else 2
        code=0 if args.checkpoint==54 else args.checkpoint
        assert f'XNU returned: reason=0x{reason:016x} code=0x{code:016x}' in log,log
        if args.checkpoint==54:
            if report.get('gpu_xnu'):assert 'mali: came up to step 6 of 6' in log and gpu_jobs.jobs==(6 if sparse_gpu_selftests else 2)
            if report.get('software_display_budget'):
                assert len(display_tunable_symbols)==3
                target_hz=report['software_display_budget']['target_hz']
                assert type(target_hz) is int and target_hz in (30,60)
                assert target_hz==30 or report.get('graphics_mode')=='metal-compositor'
                expected={'__ZL7gFilter':0,'__ZL10gRefreshHz':target_hz,'__ZL8gThreads':1}
                for symbol,value in expected.items():
                    physical=cfg['XNU_PHYS_BASE']+display_tunable_symbols[symbol]-cfg['XNU_VIRT_BASE']
                    actual=struct.unpack('<I',uc.mem_read(physical,4))[0]
                    assert actual==value,(symbol,actual,value)
            assert 'loader_return_after expired' in log,'Timed userspace boot did not reach its return timer'
            if keys_model:
                assert keys_model.transactions>0 and keys_model.transactions==keys_model.clears
                assert 'KK9 keys final:' in log and 'failures=0 drained=1' in log
            if ft_model:
                assert 'KK9 FT final: attempted=1 status=0 id=0x87 restored=1 clock_failed=0' in log
                if ft_model.reset_release:assert 'KK9 FT reset: prepared=1 changed=1 original=0 restored=1' in log
                if ft_model.touch:
                    assert re.search(r'KK9 FT touch final: packets=\d+ invalid=0 down=1 move=1 up=1 failures=0 primed=1 restored=1',log)
                    if report.get('native_ft_calibration'):
                        assert 'KK9 FT rejected: all_ff=0 format=0 standard=0' in log
                        expected=f'KK9 FT calibration down: n=0 id=0 x={100*65535//1080} y={200*65535//2408} ticks='
                        assert expected in log and log.count('KK9 FT calibration down:')==1
            if report.get('timed_runtime_seconds',5)>20:
                pets=[int(n) for n in re.findall(r'KINGKONG9 watchdog: reloads=(\d+)',log)]
                assert pets and max(pets)>=2,'Periodic watchdog service did not execute'
        if args.checkpoint==50:
            assert 'Early boot services initialized' in log
        if args.checkpoint in (51,52,53,54):
            assert 'Kernel lockdown and CPU restrictions completed' in log
            assert 'Bootstrap IRQ guard restored=1' in log
            assert len(irq_handlers)==gic.acks
        if args.checkpoint in (52,53,54):
            assert 'BSD root filesystem mounted and root vnode installed' in log
            if report.get('ufs_apfs_root'):assert apfs_mounts==[{'entered':True,'return':0}] and not mockfs_mounts,(apfs_mounts,mockfs_mounts)
        if args.checkpoint==53:
            assert 'Darwin userspace PID 1 reached getpid checkpoint' in log
            if report.get('ufs_system_root'):
                assert 'apfs: device 1,1' in log and '"hakios"' in log
                assert any(e['syscall']==59 for e in userspace.events),'stage0 did not exec helper init'
            else:assert 'Hello from user space on Darwin!' in log
            assert any(e['syscall']==20 and e['el']==0 for e in userspace.events)
        if args.checkpoint in (27,28,29):
            mode='clock IRQ' if args.checkpoint==29 else 'IRQ' if args.checkpoint==28 else 'poll'
            assert f'Timer {mode} checkpoint: events={0 if missing_timer else 2} enables_restored=1' in log
        if args.checkpoint in (28,29):
            assert len(irq_handlers)==(0 if missing_timer else 2)
        if args.checkpoint==29:
            assert len(clock_handlers)==(0 if missing_timer else 2)
        assert 'Timer state restored and verified' in log
        if gic: assert 'GIC state restored and verified' in log
    else:
        assert not xnu
        expected='Framebuffer state changed; XNU display declined' if bad_framebuffer and report.get('xnu_framebuffer') else 'UFS APFS image invalid; returning to Android' if bad_bulk else 'GIC initial state rejected' if gic_reject else ('XNU return slot rejected' if corrupt else ('EL1 entry required' if el!=1 else 'Single-core DT CPU/timer check rejected'))
        if report.get('gpu_xnu') and gpu_power_scenario!='success':expected='GPU restoration incomplete; declining XNU'
        assert expected in log,log
    if ft_model:ft_model.verify(bool(xnu))
    if gpu_power:
        gpu_power.verify(el==1 and bool(freq))
        if el==1 and freq:
            assert ' restored=0x0000000000000001 remaining_domains=0x0000000000000000' in log
            success=gpu_power_scenario=='success'
            assert ('GPU power cycle: powered=0x%016x'%int(success)) in log
            if report.get('gpu_jobs') and success:
                completed=2 if gpu_job_scenario=='success' else 1 if gpu_job_scenario=='second-timeout' else 0
                assert ('GPU jobs: completed=0x%016x'%completed) in log
    if wifi_firmware:
        ran=el==1 and bool(freq) and gpu_pmic_scenario=='success' and gpu_power_scenario=='success'
        wifi_firmware.verify(ran)
        if ran:
            if not gpu_job_scenario.startswith('bad-'):assert 'WiFi firmware: source_ok=0x0000000000000003 backed_up=0x0000000000000003 loaded=0x0000000000000003 restored=0x0000000000000001' in log
            else:assert ' loaded=0x0000000000000000 restored=0x0000000000000001' in log
            if wifi_mcu and not gpu_job_scenario.startswith('bad-'):
                ready=gpu_job_scenario in ('success','mcu-late-ready') or gpu_job_scenario.startswith(('btif-','wlan-'))
                assert (' ready=0x%016x reset=0x0000000000000001 restored=0x0000000000000001'%int(ready)) in log
                if report.get('wifi_btif_query') and ready:
                    from parse_wifi_btif import parse as parse_btif
                    btif=parse_btif(log.encode())
                    assert btif['complete']==(gpu_job_scenario in ('success','mcu-late-ready','btif-clock-on-idle') or gpu_job_scenario.startswith(('btif-full-','btif-init-','wlan-')))
                    assert btif.get('restored')==1
                    if report.get('wifi_stp_full'):
                        from parse_wifi_stp import parse as parse_stp
                        stp=parse_stp(log.encode())
                        assert stp['complete']==(gpu_job_scenario in ('success','mcu-late-ready','btif-clock-on-idle') or gpu_job_scenario.startswith(('btif-init-','wlan-')))
                        if report.get('wifi_wmt_init'):
                            from parse_wifi_init import parse as parse_init
                            init=parse_init(log.encode(),json.loads((OUT/'wifi-wmt-init-plan.json').read_text()))
                            assert init['verified']==(gpu_job_scenario in ('success','mcu-late-ready','btif-clock-on-idle') or gpu_job_scenario.startswith('wlan-'))
                            if gpu_job_scenario=='btif-init-oversize':
                                assert init['failure']==dict(header=0x674170b6,length=65,at=0)
                                assert init['raw'][-71:]==[0xb6,0x70,65,0x67]+[0x41]*65+[0,0]
                            if init['verified'] and report.get('wifi_wmt_extended'):
                                assert init['steps'][5]['length']==558
                            if report.get('wifi_wlan_state'):
                                from parse_wifi_wlan_state import parse as parse_wlan
                                wlan=parse_wlan(log.encode())
                                assert wlan['complete']==(init['verified'] and gpu_job_scenario not in ('wlan-invalid','wlan-timeout'))
                                assert wlan['ready_for_dma']==(wlan['complete'] and gpu_job_scenario not in ('wlan-dma-busy','wlan-foreign-ring'))
                                if report.get('wifi_wlan_rom'):
                                    from parse_wifi_wlan_rom import parse as parse_rom
                                    rom=parse_rom(log.encode())
                                    assert rom['complete']==(wlan['ready_for_dma'] and (gpu_job_scenario in
                                        ('success','mcu-late-ready','btif-clock-on-idle','wlan-already-owned','wlan-rom-cleanup-reset') or gpu_job_scenario.startswith(('wlan-download-','wlan-cap-','wlan-listen-'))))
                                    if wifi_mcu.ram_writes:assert rom['fields']['memory_restored']==1
                                    if report.get('wifi_wlan_download'):
                                        from parse_wifi_wlan_download import parse as parse_download
                                        download=parse_download(log.encode())
                                        assert download['complete']==(len(wifi_mcu.main_commands)==12 and wifi_mcu.download_scenario=='success')
                                        if report.get('wifi_wlan_capability'):
                                            from parse_wifi_wlan_capability import parse as parse_cap
                                            cap=parse_cap(log.encode())
                                            assert cap['complete']==(download['complete'] and wifi_mcu.cap_scenario in ('success','async')),cap
                                            if cap['complete']:
                                                assert cap['fields']['ignored']==int(wifi_mcu.cap_scenario=='async')
                                                assert cap['fields']['product']==0x6631
                                            if report.get('wifi_wlan_listen'):
                                                from parse_wifi_listen import parse as parse_listen
                                                received=parse_listen(log.encode())
                                                case=wifi_mcu.listen_scenario
                                                assert received['fields'],received
                                                assert received['scan_complete']==(cap['complete'] and case in ('success','quiet','stale')),received
                                                assert received['beacon_rx_verified']==(cap['complete'] and case in ('success','stale')),received
                                                if cap['complete']:
                                                    want=dict(foreign=1,ring=3,basic=4,activate=5,request=6,oversize=7,deactivate=9)
                                                    want.update({'irq':1,'mask-drop':1})
                                                    assert received['fields']['error']==want.get(case,0),received
                                                    if received.get('guard'):
                                                        mask=received['guard']['rejected_mask']
                                                        assert mask=={'foreign':0x80008,'irq':0x2000200,'mask-drop':0x2000000}.get(case,0),received
                                                        if case in ('success','stale'):assert received['guard']['irq_mask']==[0x20000000,0]
                                                        if case=='foreign':assert received['guard']['rx0_count']==[8,8]
                                                    if case=='stale':assert received['fields']['events']==2
    if wifi_supplies:
        wifi_supplies.verify(el==1 and bool(freq))
        if el==1 and freq:
            expected=gpu_pmic_scenario=='success'
            assert (' powered=0x%016x restored=0x0000000000000001'%int(expected)) in log
            if wifi_power and gpu_pmic_scenario=='success':
                assert (' identified=0x%016x restored=0x0000000000000001'%int(gpu_power_scenario=='success')) in log
    if wifi_state:
        wifi_state.verify(el==1 and bool(freq))
        if el==1 and freq and gpu_pmic_scenario=='success':
            assert 'WiFi snapshot complete: count=0x000000000000000a channel_idle=0x0000000000000001' in log
    if gpu_pmic:
        gpu_pmic.verify(el==1 and bool(freq))
        if el==1 and freq and gpu_pmic_scenario=='success':
            assert 'GPU rails complete: count=0x0000000000000009 channel_idle=0x0000000000000001' in log
    if gpu_values and el==1 and freq:
        assert gpu_reads==list(gpu_values)
        assert 'GPU power read-only snapshot complete' in log
        for address,value in gpu_values.items():
            assert struct.unpack('<I',uc.mem_read(address,4))[0]==value
    elif gpu_values:assert not gpu_reads
    results.append({'case':name,'passed':True,'real_xnu_entered':bool(xnu),'extra_ram_pages':len(extra_ram),
                    'wifi_state_read_only_fixture':bool(wifi_state),
                    'wifi_supply_fixture':bool(wifi_supplies),
                    'wifi_supply_writes':wifi_supplies.writes if wifi_supplies else [],
                    'wifi_supply_restored':bool(wifi_supplies),
                    'wifi_radio_domain_clock_access_permitted':bool(wifi_power),
                    'wifi_power_fixture':bool(wifi_power),
                    'wifi_power_restored':bool(wifi_power),
                    'wifi_radio_read_addresses':wifi_power.radio_reads if wifi_power else [],
                    'wifi_radio_writes_permitted':bool(wifi_mcu),
                    'wifi_pdma_writes_permitted':bool(report.get('wifi_wlan_rom')),
                    'wifi_firmware_fixture':bool(wifi_firmware),
                    'wifi_emi_restored':bool(wifi_firmware),
                    'wifi_emi_poweroff_restore_checked':bool(report.get('wifi_wlan_download')),
                    'wifi_mcu_reset_held_during_copy':bool(wifi_firmware),
                    'wifi_mcu_fixture':bool(wifi_mcu),
                    'wifi_btif_fixture':bool(report.get('wifi_btif_query')),
                    'wifi_btif_query_only':bool(report.get('wifi_btif_query') and not report.get('wifi_stp_full')),
                    'wifi_stp_negotiation_only':bool(report.get('wifi_stp_full') and not report.get('wifi_wmt_init')),
                    'wifi_wmt_init_only':bool(report.get('wifi_wmt_init') and not report.get('wifi_wlan_state')),
                    'wifi_wlan_ownership_only':bool(report.get('wifi_wlan_state') and not report.get('wifi_wlan_rom')),
                    'wifi_wlan_rom_query_only':bool(report.get('wifi_wlan_rom') and not report.get('wifi_wlan_download')),
                    'wifi_wlan_download_fixture':bool(report.get('wifi_wlan_download')),
                    'wifi_capability_fixture':bool(report.get('wifi_wlan_capability')),
                    'wifi_listen_fixture':bool(report.get('wifi_wlan_listen')),
                    'wifi_wlan_reserved_ram_restored':bool(report.get('wifi_wlan_rom')),
                    'wifi_calibration_extended_checked':bool(report.get('wifi_wmt_extended')),
                    'wifi_wlan_ownership_restored':wifi_mcu.wlan_own==wifi_mcu.wlan_saved_own if report.get('wifi_wlan_state') else None,
                    'wifi_radio_calibration_permitted':bool(report.get('wifi_wmt_init')),
                    'wifi_mcu_reset_before_restore':bool(wifi_mcu),
                    'wifi_always_on_reads':wifi_state.always_reads if wifi_state else [],
                    'wifi_pmic_read_commands':wifi_state.commands if wifi_state else [],
                    'wifi_power_or_pmic_writes_permitted':False,
                    'native_ft_id_read_commands':ft_model.commands if ft_model else None,
                    'native_ft_pin_state_restored':True if ft_model else None,
                    'native_ft_report_frames':ft_model.report_frames if ft_model else None,
                    'native_key_read_transactions':keys_model.transactions if keys_model else None,
                    'native_key_read_acknowledgements':keys_model.clears if keys_model else None,
                    'apfs_mountroot_calls':apfs_mounts,'mockfs_mountroot_calls':len(mockfs_mounts),
                    'timer_state_restored':True,'gic_state_restored':True if gic else None,
                    'display_read_only_fixture':'PROBE_OVL0' in cfg,
                    'gpu_power_read_only_fixture':bool(gpu_values),'gpu_power_register_reads':gpu_reads,
                    'gpu_pmic_read_commands':gpu_pmic.commands if gpu_pmic else [],
                    'gpu_pmic_writes_permitted':False,
                    'gpu_power_cycle_fixture':bool(gpu_power),'gpu_power_register_writes':len(gpu_power.writes) if gpu_power else 0,
                    'gpu_power_configuration_restored':True if gpu_power else None,
                    'gpu_fixed_jobs_fixture':bool(gpu_jobs),'gpu_dma_stopped_before_android':not gpu_jobs.inflight if gpu_jobs else None,
                    'gpu_xnu_handoff_fixture':bool(report.get('gpu_xnu')),
                    'framebuffer_drawn':bool(frame_shown),'framebuffer_pixels_and_guards_restored':True if 'PROBE_FB_BASE' in cfg else None,
                    'display_hold_synthetic_counter':'PROBE_FB_BASE' in cfg,
                    'gic_model_scope':('modeled EL1 exception entry; real XNU IRQ handler and exception return' if args.checkpoint in (28,29,51,52,53,54) else 'polled virtual-timer fixture; no CPU exception injection' if args.checkpoint>=27 else 'initialization only; no interrupt delivery; CNTV_CVAL MSR modeled due to native emulator defect') if gic else None,
                    'irq_exception_entry_fixture':args.checkpoint in (28,29,51,52,53,54),'real_xnu_irq_handler_visits':len(irq_handlers),
                    'synthetic_counter_step_ticks':gic.counter_step if hasattr(gic,'counter_step') else None,
                    'synthetic_elapsed_jump_after_helper_init_seconds':synthetic_elapsed_jump,
                    'synthetic_watchdog_clock_advance_seconds':synthetic_watchdog_advance,
                    'real_xnu_rtclock_handler_visits':len(clock_handlers),
                    'guest_translation_faults_delivered':len(faults.events) if faults else 0,
                    'el0_svc_calls':userspace.events if userspace else [],
                    'ufs_register_reads':ufs_reads,'ufs_storage_writes_permitted':False,
                    'ufs_native_read_commands':ufs_model.commands if ufs_model else 0,
                    'large_system_dma_modeled':bool(report.get('ufs_system_root')),
                    'system_model_commands':ufs_model.system_commands if ufs_model else 0,
                    'ufs_controller_restored':False if 'PROBE_UFS_COLD_READ' in cfg else True if ufs_model else None,
                    'ufs_controller_disabled_for_handoff':bool('PROBE_UFS_COLD_READ' in cfg and ufs_model.commands),
                    'read_only_gic_fixture':'PROBE_GICD' in cfg and not gic})
    print(name,'PASS',flush=True)
run('real-xnu-el1-return')
if report.get('wifi_state_read_only_snapshot'):
    for scenario in ('foreign-busy','uninitialized','invalid','wrong-chip','timeout'):
        run('wifi-state-'+scenario,gpu_pmic_scenario=scenario)
if report.get('wifi_supply_cycle'):
    for scenario in ('foreign-busy','uninitialized','wrong-chip','domain-on','rails-on','read-timeout','rail-status-off',
                     *('drop-'+str(i) for i in range(1,8))):
        run('wifi-supply-'+scenario,gpu_pmic_scenario=scenario)
if report.get('wifi_power_cycle'):
    for scenario in ('xo-drop','pinmux-drop','reset-drop','clock-drop','primary-timeout','secondary-timeout','wrong-id',
                     *('release-'+str(i) for i in range(4))):
        run('wifi-power-'+scenario,gpu_power_scenario=scenario)
if report.get('wifi_firmware_copy'):
    for scenario in ('bad-source','bad-readback'):
        run('wifi-firmware-'+scenario,gpu_job_scenario=scenario)
if report.get('wifi_mcu_start'):
    for scenario in ('vcn28-off','stale-ready','config-drop','release-drop','idle-timeout','late-ready'):
        run('wifi-mcu-'+scenario,gpu_job_scenario='mcu-'+scenario)
if report.get('wifi_btif_query'):
    for scenario in ('clock-drop','config-drop','tx-busy','no-rx','oversize','dma-on','clock-on-idle','irq-owned'):
        run('wifi-btif-'+scenario,gpu_job_scenario='btif-'+scenario)
if report.get('wifi_stp_full'):
    for scenario in ('set-timeout','query-timeout','bad-crc','bad-header','query-tx-busy','ack-tx-busy'):
        run('wifi-btif-full-'+scenario,gpu_job_scenario='btif-full-'+scenario)
if report.get('wifi_wmt_init'):
    for scenario in ('first-reject','adie-reject','calibration-timeout','late-crc'):
        run('wifi-btif-init-'+scenario,gpu_job_scenario='btif-init-'+scenario)
    if report.get('wifi_wmt_init_capture'):
        run('wifi-btif-init-oversize',gpu_job_scenario='btif-init-oversize')
    if report.get('wifi_wmt_extended'):
        for scenario in ('length','reject','crc','overflow'):
            run('wifi-btif-init-calibration-'+scenario,gpu_job_scenario='btif-init-calibration-'+scenario)
if report.get('wifi_wlan_state'):
    for scenario in ('invalid','timeout','dma-busy','foreign-ring','already-owned'):
        run('wifi-wlan-'+scenario,gpu_job_scenario='wlan-'+scenario)
if report.get('wifi_wlan_rom'):
    for scenario in ('own-timeout','foreign-ring','protect-timeout','register-drop','tx-timeout','rx-timeout',
                     'reply-address','short-rx','wrong-version','cleanup-busy','cleanup-reset','backup-corrupt','high-address'):
        run('wifi-wlan-rom-'+scenario,gpu_job_scenario='wlan-rom-'+scenario)
if report.get('wifi_wlan_download'):
    for scenario in ('source-hash','config-reject','tx-timeout','rx-timeout','bad-seq','emi-readback',
                     'start-reject','ready-timeout','already-ready','short-rx'):
        run('wifi-wlan-download-'+scenario,gpu_job_scenario='wlan-download-'+scenario)
if report.get('wifi_wlan_capability'):
    for scenario in ('foreign','pause','scheduler','tx','rx','async','stale','bad-tlv','bad-ring'):
        run('wifi-cap-'+scenario,gpu_job_scenario='wlan-cap-'+scenario)
if report.get('wifi_wlan_listen'):
    for scenario in ('foreign','irq','mask-drop','ring','basic','activate','request','oversize','deactivate','quiet','stale'):
        run('wifi-listen-'+scenario,gpu_job_scenario='wlan-listen-'+scenario)
if report.get('gpu_jobs'):
    for scenario in ('reset-timeout','core-timeout','as-timeout','job-timeout','second-timeout','mmu-fault','wrong-value'):
        run('gpu-job-'+scenario,gpu_job_scenario=scenario)
if report.get('gpu_power_cycle') and args.checkpoint==20:
    for scenario in ('rail-off','low-voltage','pll-wrong','already-powered','wrong-gpu',
                     *('power-on-'+str(i) for i in range(4)),*('sram-on-'+str(i) for i in range(4))):
        run('gpu-power-'+scenario,gpu_power_scenario=scenario)
if report.get('gpu_pmic_read_only_snapshot'):
    for scenario in ('foreign-busy','uninitialized','invalid','timeout'):
        run('gpu-pmic-'+scenario,gpu_pmic_scenario=scenario)
if report.get('ufs_apfs_root'):run('corrupt-apfs-load-declines-xnu',bad_bulk=True)
if cfg.get('PROBE_UFS_HS_G1'):run('failed-hs-change-declines-xnu',bad_bulk='hs-power-result-zero')
if report.get('ufs_system_root'):run('corrupt-system-load-declines-xnu',bad_bulk='system-corrupt-data')
run('el2-declines-xnu',el=2)
run('corrupt-return-slot-declines-xnu',corrupt=True)
if 'XNU_DEVICE_TREE' in cfg: run('zero-timer-declines-xnu',freq=0)
if args.checkpoint>=21: run('unavailable-gic-declines-xnu',gic_reject=True)
if 'PROBE_FB_BASE' in cfg: run('changed-display-declines-drawing',bad_framebuffer=True)
if args.checkpoint in (27,28,29):
    run('combined-eoi-mode',split_eoi=False)
    run('missing-timer-returns-failure',missing_timer=True)
if args.list_cases:
    print(json.dumps(listed_cases));sys.exit(0)
if args.case:
    assert args.case in listed_cases and len(results)==1
    target=OUT/'emulator-cases'/args.batch_id
    target.mkdir(parents=True,exist_ok=True)
    target=target/(args.case+'.json')
else:target=OUT/'emulator-tests.json'
target.write_text(json.dumps({'image_sha256':report['image_sha256'],'tests':results,'actual_hardware_proven':False},indent=2)+'\n')
