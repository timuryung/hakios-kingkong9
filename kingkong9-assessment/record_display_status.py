"""Record bounded display experiments from captured hardware evidence."""
import argparse,json,re
from pathlib import Path
P=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('revision');ap.add_argument('--trial');args=ap.parse_args()
assert re.fullmatch(r'ufs-system-fb-v\d+',args.revision)
e=P/('xnu-bringup/checkpoint-54-avb-'+args.revision)
if args.trial:
    assert re.fullmatch(r'[a-z0-9-]+',args.trial)
    e=e/'hardware-trials'/args.trial
s=json.loads((e/'device-test-state.json').read_text())
b=json.loads((e/'build-verification.json').read_text())
assert s['image_sha256']==b['image_sha256']
assert all(s[k] for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
log=(e/'device-console-ramoops.txt').read_text(errors='replace')
frame_counts=[int(n) for n in re.findall(r'MiniIOMobileFramebuffer: (\d+) frames in ',log)]
display={'evidence':e.relative_to(P).as_posix(),'image_sha256':b['image_sha256'],
    'kernel_sha256':b['xnu_sha256'],'timed_runtime_seconds':b['timed_runtime_seconds'],
    'framebuffer_startup_marker_captured':s['xnu_framebuffer_service_started'],
    'framebuffer_service_started':s['xnu_framebuffer_service_started'] or any(frame_counts),
    'captured_frame_count_samples':frame_counts,
    'framebuffer_pixels_changed':s['xnu_framebuffer_pixels_changed'],
    'framebuffer_restored':s['xnu_framebuffer_restored'],
    'timed_return_seen':s['timed_return_banner_seen'],
    'display_scale_messages':re.findall(r'[^\n]*(?:MG scale:|Invalid point scale|initial main screen size:)[^\n]*',log),
    'springboard_faults':re.findall(r'hakios: SpringBoard: signal [^\n]+',log),
    'springboard_hang_diagnostics':re.findall(r'[^\n]*(?:SpringBoard hang:|!sb hang #)[^\n]*',log),
    'ios_lockscreen_proven':False,'ios_home_screen_reported':False,'native_touch_proven':False,
    'normal_rooted_a_restored':True,'boot_b_hash_verified':True,
    'current_super_prefix_sha256':s['verified_super_sha256'],
    'log_middle_omitted':'pstore log middle omitted' in log,
    'kernel_watchdog_samples':s.get('kernel_watchdog_samples',[]),
    'kernel_watchdog_periodic_reload_seen':s.get('kernel_watchdog_periodic_reload_seen',False),
    'scope':'Bounded hardware experiment; absence of a fault in a truncated log does not prove stability.'}
observation=e/'user-screen-observation.json'
if observation.exists():
    observed=json.loads(observation.read_text());assert observed['image_sha256']==b['image_sha256']
    display['user_screen_observation']=observed
    display['ios_lockscreen_proven']=bool(observed.get('ios_lockscreen_visible') and observed.get('framebuffer_sample_confirms_lockscreen'))
    display['ios_home_screen_reported']=bool(observed.get('ios_home_screen_visible'))
(e/'display-result.json').write_text(json.dumps(display,indent=2)+'\n')
for relative in ('components/manifest.json','port-draft/readiness.json','storage-loader/status.json'):
    path=P/relative;value=json.loads(path.read_text())
    value['display_hardware']=display
    if relative=='components/manifest.json':
        value['current_kernel_device_boot_tested']=value['files']['xnu-arm64.experimental.macho']['sha256']==b['xnu_sha256']
        value['device_boot_tested']=value['current_kernel_device_boot_tested']
        if value['current_kernel_device_boot_tested']:
            value['current_kernel_hardware_evidence']=[(e/'device-test-state.json').relative_to(P).as_posix()]
        value['device_test_scope']=f"{b['timed_runtime_seconds']}-second display experiment; lock screen proven={display['ios_lockscreen_proven']}; native touch unproven"
        value['status']='Experimental iOS lock screen verified; native touch incomplete' if display['ios_lockscreen_proven'] else 'Experimental iOS graphical shell reported by user; native touch incomplete' if display['ios_home_screen_reported'] else 'Experimental iOS userspace and framebuffer integration; graphical startup incomplete'
    if relative=='port-draft/readiness.json':
        value['additional_blockers']=([] if display['ios_lockscreen_proven'] else [
            'Framebuffer service starts, but a visible iOS lock screen is not yet proven.'])+[
            'Native FT8725 touch integration remains incomplete.',
            'SpringBoard main thread waits in synchronous CoreServices XPC during Control Center startup.' if display['springboard_hang_diagnostics'] else 'Home screen reported by user; application reliability remains unvalidated.' if display['ios_home_screen_reported'] else 'Graphical startup remains incomplete.',
            'Five-minute kernel watchdog/return proven; general sustained operation unvalidated.' if display['kernel_watchdog_periodic_reload_seen'] else 'Sustained operation and kernel watchdog handling remain incomplete.']
    path.write_text(json.dumps(value,indent=2)+'\n')
text=f'''CUBOT KINGKONG 9 - current status (2026-12-05)

Last completed recovery: normal rooted Android V33 on A, restored and hash-verified.
Stock boot B and installed super metadata prefix verified after the experiment.
Both Android slots previously boot-tested. B shares Android system bytes with A.

Installed: approved read-only darwin LP mapping and 2,481,979,392-byte bundle.
Native UFS loading, System/helper APFS mounting, helper init and Apple launchd
startup are hardware-proven. SpringBoard starting does not prove a lock screen.

Latest display experiment: checkpoint 54 {args.revision}, {b['timed_runtime_seconds']} seconds.
Framebuffer service started: {display['framebuffer_service_started']}
Framebuffer pixels changed: {display['framebuffer_pixels_changed']}
Full framebuffer restored: {display['framebuffer_restored']}
SpringBoard faults captured: {len(display['springboard_faults'])}
SpringBoard hang diagnostic lines: {len(display['springboard_hang_diagnostics'])}
Lock screen visually proven: {display['ios_lockscreen_proven']}
Home screen reported by user: {display['ios_home_screen_reported']}
Periodic kernel watchdog reload observed: {display['kernel_watchdog_periodic_reload_seen']}
Log middle omitted to preserve recovery tail: {display['log_middle_omitted']}
Display mode metadata now supplies a 3x, 1125x2436 virtual canvas and sRGB.
Physical panel is 1080x2408; virtual canvas is scaled by the framebuffer driver.

Not proven: {'' if display['ios_lockscreen_proven'] else 'iOS lock screen, '}working native FT8725 touch, sustained operation.
The XNU text screen is a diagnostic log, not an iOS interface.
The earlier fb-v2 run crashed in FBSDisplayMode validation with scale zero.

Evidence: {display['evidence']}/display-result.json
          {display['evidence']}/device-console-ramoops.txt
          {display['evidence']}/xnu-screen-sample.png
Recovery: dual-slot/RECOVERY.txt
'''
(P/'CURRENT-STATUS.txt').write_text(text)
print(json.dumps(display,indent=2))
