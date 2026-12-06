"""Consolidate observed recovery and entry-test results without phone operations."""
import json
from pathlib import Path
HERE=Path(__file__).resolve().parent
def read(p): return json.loads((HERE/p).read_text())
def write(p,v): (HERE/p).write_text(json.dumps(v,indent=2)+'\n')
result=read('entry-probe/device-result.json')
restored=read('entry-probe/final-android-state.json')
assert result['entry_marker_seen'] and result['flashed_image_prefix_matches']
assert restored['normal_rooted_boot_restored'] and restored['root_verified']
state=read('dual-slot/applied-status.json')
state['physical_key_fastboot_verified']=True
state['current_android_state']=restored
write('dual-slot/applied-status.json',state)
ready=read('port-draft/readiness.json')
ready['android_fallback']=state
ready['latest_loader_checks']='Full make check passed including zero/legacy-offset diagnostic layout; real stackless entry and Android handoff proven on the phone. Normal rooted A restored.'
ready['entry_probe_device_result']=result
ready['final_android_state']=restored
ready['additional_blockers']=[
    'Full XNU loader and kernel have not executed on MT6789; a complete board configuration and safe XNU allocations remain unvalidated.',
    'Only the minimal stackless entry/logging/Android handoff path has been proven on hardware.',
    'Existing MediaTek storage path expects eMMC; this phone uses UFS and needs a compatible driver or proven RAM delivery path.',
    'The 2,476,732,416-byte system image needs delivery outside the 64 MiB boot image; no additional system partition has been authorized or written.',
    'Display framebuffer pitch/pixel layout and FT8725 touch support are not validated for XNU; GPU support is also unfinished.'
]
write('port-draft/readiness.json',ready)
diagnostics=read('root-preparation/device-diagnostics.json')
diagnostics['current_action']='Both Android slots tested; physical-key Fastboot verified; minimal custom entry/logging/Android handoff proven. Normal rooted A restored and full boot partition hash verified. No working XNU/iOS boot.'
diagnostics['dual_slot_boot_validation']=state
diagnostics['entry_probe']=result
diagnostics['final_android_state']=restored
write('root-preparation/device-diagnostics.json',diagnostics)
components=read('components/manifest.json')
components['limitations'][1]='Live memory/ramoops captured and minimal Android handoff proven; full XNU loader allocations and framebuffer configuration remain unvalidated.'
write('components/manifest.json',components)
(HERE/'CURRENT-STATUS.txt').write_text('''CUBOT KINGKONG 9 port status - 2026-12-04

Current phone: normal rooted Android V33 on slot A, boot completed.
Both Android slots have booted; hardware-key Fastboot access is verified.
B uses its own metadata map of the same stock read-only system bytes as A.
It is a boot-image fallback, not an independent backup; OTA changes may invalidate it.

Executed on phone: the stackless headless ARM64 entry diagnostic.
Its exact persistent-log marker was captured; Android then booted normally.
The diagnostic was removed by restoring the saved rooted A image. Its complete
partition hash, stock boot B hash and shared partition maps were verified afterward.

Not achieved: a working iOS port. XNU and iOS userspace have not booted here.
Offline XNU/APFS components are not flashable boot images. Next required work:
full MT6789 kernel bring-up and memory layout, UFS or RAM system-image delivery,
and display/touch integration. The 2.47 GB system component does not fit boot A.

Evidence:
  entry-probe/device-result.json
  entry-probe/console-ramoops-0.txt
  entry-probe/emulator-tests.json
  entry-probe/final-android-state.json
  dual-slot/applied-status.json
  dual-slot/RECOVERY.txt
  logs/loader-port-checks.log
''')
print('Recovery and successful diagnostic evidence recorded; working-iOS status remains false.')
