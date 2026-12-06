"""Record only completed hardware cycles with verified Android restoration."""
import json
from pathlib import Path
p=Path(__file__).resolve().parent
completed={}
for path in sorted((p/'xnu-bringup').glob('checkpoint-*-avb*/device-test-state.json'),key=lambda q:q.stat().st_mtime):
    state=json.loads(path.read_text())
    if state['checkpoint']==27 and not state.get('two_polled_timer_events_verified'): continue
    if state['checkpoint']==28 and not state.get('cpu_irq_exception_delivery_proven'): continue
    if state['checkpoint']==29 and not state.get('clock_irq_dispatch_proven'): continue
    if state['checkpoint']==50 and not state.get('early_boot_services_initialized'): continue
    if state['checkpoint']==51 and not all(state.get(k) for k in ('kernel_lockdown_reached','bootstrap_irq_guard_restored')): continue
    if state['checkpoint']==52 and not all(state.get(k) for k in ('ram_root_mounted','bootstrap_irq_guard_restored')): continue
    if state['checkpoint']==53 and not all(state.get(k) for k in ('darwin_pid1_getpid_reached','darwin_userspace_console_output_seen','ram_root_mounted','bootstrap_irq_guard_restored')): continue
    if state['checkpoint']>=21 and not all(state.get(k) for k in
            ('timer_state_restore_verified','gic_state_restore_verified')):
        continue
    if all(state.get(k) for k in ('requested_xnu_checkpoint_seen','flashed_bytes_verified','normal_rooted_a_restored',
                                  'boot_b_stock_hash_verified','shared_super_unchanged')):
        completed[state['checkpoint']]=str(path.relative_to(p))
assert completed
latest=max(completed)
readiness_path=p/'port-draft/readiness.json'
r=json.loads(readiness_path.read_text())
r['additional_blockers']=[
    ('A static Darwin PID 1 test executes, but Apple userspace services and the iOS lock screen have not booted.' if 53 in completed else 'Real XNU early startup is proven, but full kernel initialization and iOS userspace boot remain incomplete.'),
    'UFS storage and delivery of the 2,476,732,416-byte system image under the boot_a-only constraint are not implemented.',
    'Display, FT8725 touch, and GPU support are not validated for this phone.'
]
r['xnu_hardware_checkpoints']={'passed':sorted(completed),'evidence':completed,
    'ios_userspace_booted':False,'normal_rooted_a_restored':True,
    'boot_b_stock_hash_verified':True,'shared_super_metadata_unchanged':True}
r['next_stage_definitions']={
    '22':'Mach virtual-memory bootstrap completed',
    '23':'Scheduler structures initialized; interrupt delivery not yet tested',
    '24':'Mach task/thread services initialized and first bootstrap thread created',
    '25':'Running bootstrap thread; scheduler services and thread daemon initialized',
    '26':'IOKit initialized, before interrupts are unmasked',
    '27':'Two timer events acknowledged by polling; both deactivated, IRQ enable banks restored',
    '28':'Two timer exceptions through XNU IRQ handling; sustained scheduling not yet tested',
    '29':'Two timer exceptions through rtclock_intr/timer_intr; sustained scheduling not yet tested',
    '50':'STARTUP_SUB_EARLY_BOOT services initialized; before ordinary interrupt unmasking',
    '51':'Kernel/IOKit lockdown and CPU restrictions completed, before BSD initialization',
    '52':'Small test RAM disk mounted as BSD root; userspace has not executed',
    '53':'Static Darwin test PID 1 executes and reaches getpid through an EL0 system call; not iOS services',
    'later':['Prove timer interrupt delivery and stable kernel services',
             'Deliver and mount root/system filesystems while retaining Android',
             'Start launchd and required userspace services',
             'Provide framebuffer services to backboardd/SpringBoard and reach lock screen',
             'Bring up touch input for interaction']}
r['checkpoint_number_is_completion_percentage']=False
r['darwin_test_userspace_executed']=53 in completed
r['next_interrupt_test_requirements']=[
    'Prove rtclock/timer-queue dispatch, sustained scheduling, and later kernel startup in separately bounded tests.',
    'Preserve complete interrupt-state restoration as tests advance into asynchronous kernel services.'
]
r['interrupt_evidence']={'polled_two_events':27 in completed,
    'xnu_irq_handler_two_events':28 in completed or 29 in completed,
    'rtclock_dispatch_two_events':29 in completed,'sustained_scheduling':False,
    'eoi_behavior':'EOIR1 followed by DIR when ICC_CTLR_EL1.EOImode is set',
    'hardware_control_value':'0x8402' if 27 in completed else None}
r['latest_loader_checks']='Earlier host make check passed; real XNU checkpoints '+str(sorted(completed))+' passed emulator cases and hardware tests with Android return and normal rooted A restoration.'
readiness_path.write_text(json.dumps(r,indent=2)+'\n')
manifest_path=p/'components/manifest.json'
m=json.loads(manifest_path.read_text())
m['status']='Experimental components; XNU hardware checkpoints '+str(sorted(completed))+' proven, iOS userspace unbooted'
m['historical_device_boot_tested']=bool(completed)
current_hash=m['files']['xnu-arm64.experimental.macho']['sha256']
current_evidence=[relative for relative in completed.values()
    if json.loads((p/relative).with_name('build-verification.json').read_text())['xnu_sha256']==current_hash]
m['current_kernel_device_boot_tested']=bool(current_evidence)
m['device_boot_tested']=bool(current_evidence)
m['current_kernel_hardware_evidence']=current_evidence
m['device_test_scope']='Bounded XNU and static Darwin PID 1 test, not a full iOS boot' if 53 in completed else 'Early XNU kernel checkpoints only, not a complete OS boot'
m['limitations'][1]='A checked 4 GiB XNU RAM window and checkpoint loader are hardware-tested; full kernel and framebuffer initialization remain unproven.'
manifest_path.write_text(json.dumps(m,indent=2)+'\n')
screen=p/'xnu-bringup/checkpoint-21-avb-screen-log/device-test-state.json'
if screen.exists():
    s=json.loads(screen.read_text())
    if all(s.get(k) for k in ('normal_rooted_a_restored','framebuffer_console_drawn',
                              'framebuffer_pixels_restored','screen_visibility_confirmed_by_user')):
        r['visible_boot_log']={'confirmed':True,'interactive_console':False,
            'ios_userspace':False,'evidence':str(screen.relative_to(p))}
        r['additional_blockers'][2]='A brief boot log is visible; persistent graphics services, FT8725 touch, and GPU support remain unvalidated.'
        readiness_path.write_text(json.dumps(r,indent=2)+'\n')
print('Recorded hardware checkpoints',sorted(completed))
