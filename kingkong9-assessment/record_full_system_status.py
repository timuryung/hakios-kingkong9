"""Record proven full-image hardware results without promoting untested builds."""
import json,re
from pathlib import Path
P=Path(__file__).resolve().parent
evidence=P/'xnu-bringup/checkpoint-54-avb-ufs-system-v2'
s=json.loads((evidence/'device-test-state.json').read_text())
b=json.loads((evidence/'build-verification.json').read_text())
assert all(s[k] for k in ('ufs_system_verified','ufs_full_system_apfs_root_mounted',
    'helper_init_started','timed_return_banner_seen','requested_xnu_checkpoint_seen',
    'normal_rooted_a_restored','boot_b_stock_hash_verified'))
assert s['image_sha256']==b['image_sha256']
log=(evidence/'device-console-ramoops.txt').read_text(errors='replace')
assert '=== 36 checks, 0 failed ===' in log and len(s['userspace_successful_checks'])==36
assert '$ exec /sbin/launchd.system' in log and 'hello from launchd.system.1' in log
springboard=re.search(r'\(user/501/com\.apple\.SpringBoard \[(\d+)\]\).*service state: running',log)
assert springboard and 'Early boot complete. Continuing system boot.' in log
proven={'evidence':str(evidence.relative_to(P)), 'image_sha256':s['image_sha256'],
    'kernel_sha256':b['xnu_sha256'],'full_system_ufs_read_verified':True,
    'full_system_apfs_mounted':True,'helper_init_pid1_executed':True,
    'apple_launchd_proven':True,'springboard_started_pid':int(springboard[1]),
    'userspace_successful_checks':s['userspace_successful_checks'],
    'timed_runtime_seconds':5,'ios_lockscreen_proven':False,
    'persistent_graphics_proven':False,'long_running_stability_proven':False,
    'display_blocker':'MiniIOMobileFramebuffer reports no usable boot framebuffer (0x0, depth 0)',
    'system_bytes':s['ufs_system_result'][2], 'system_read_commands':s['ufs_system_result'][1],
    'system_read_seconds':s['ufs_system_result'][4]/13000000,
    'system_checksum_seconds':s['ufs_system_result'][5]/13000000,
    'loader_watchdog':s['loader_watchdog'],'normal_rooted_a_restored':True,
    'boot_b_hash_verified':True,'current_super_prefix_sha256':s['verified_super_sha256']}
(P/'storage-loader/full-system-hardware.json').write_text(json.dumps(proven,indent=2)+'\n')
for rel in ('components/manifest.json','port-draft/readiness.json','storage-loader/status.json'):
    path=P/rel;value=json.loads(path.read_text());value['full_system_hardware']=proven
    if 'full_system_loading_implemented' in value:value['full_system_loading_implemented']=True
    if rel=='storage-loader/status.json':
        value.update(latest_evidence=proven['evidence'],native_driver_model_cases=58,
            complete_image_emulator_cases=9,full_system_apfs_hardware_proven=True,
            ios_userspace_started=True,full_ios_booted=False)
    if rel=='port-draft/readiness.json':
        value['additional_blockers']=[
            'Apple launchd and SpringBoard started during a five-second test; the visible iOS lock screen is not yet proven.',
            'Persistent graphics services, FT8725 touch, and GPU support remain unvalidated.',
            'Long-running kernel watchdog handling and platform integration remain incomplete.']
    if rel=='components/manifest.json':
        value['limitations']=[v for v in value['limitations'] if not v.startswith('No validated system-image delivery')]
        value['device_test_scope']='Five-second full-image boot: helper init passes 36 checks, Apple launchd and SpringBoard start; no visible iOS lock screen'
        value['status']='Experimental full-image iOS userspace startup proven; graphics and sustained operation incomplete'
        value['current_kernel_device_boot_tested']=value['files']['xnu-arm64.experimental.macho']['sha256']==b['xnu_sha256']
        value['device_boot_tested']=value['current_kernel_device_boot_tested']
        value['current_kernel_hardware_evidence']=[str((evidence/'device-test-state.json').relative_to(P))]
    path.write_text(json.dumps(value,indent=2)+'\n')
status='''CUBOT KINGKONG 9 - current status (2026-12-05)

Installed: approved read-only darwin LP mapping and 2,481,979,392-byte bundle.
All six metadata copies and complete on-device bundle SHA-256 verified.
Existing Android mappings and contents preserved. Android A and B both booted.

Proven on the phone with checkpoint 54 ufs-system-v2:
- Read the 2,476,732,416-byte System image through 37,792 native UFS commands.
- Verified its full checksum, mounted System and helper APFS filesystems.
- Executed stage0, then /hakios/sbin/init as PID 1; all 36 self-checks passed.
- Executed Apple's /sbin/launchd.system. Launchd completed early boot and started
  services including SpringBoard (PID 7), backboardd, notifyd, logd and cfprefsd.
- The five-second timer expired and returned control to the loader as intended.
- Returned to Android; restored and hash-verified normal rooted boot A.
- Verified stock boot B and the installed super metadata prefix.
- Kept watchdog mode/timeout unchanged; refreshed it during load and hashing.

Not yet proven: long-running iOS services, interactive console,
permanent display/touch support, or an iOS lock screen. MiniIOMobileFramebuffer
reports no usable boot framebuffer (0x0, depth 0). The visible five-second
XNU log is a diagnostic screen. Checkpoint numbers are not a completion percentage.

Current phone: normal rooted Android V33 on A. B remains the Android fallback.
B has its own LP map of the same read-only Android system bytes as A; it is not
an independent system backup. Android OTA changes can invalidate these maps.

Evidence: storage-loader/full-system-hardware.json
          storage-loader/install-plan/android-boot-tests.json
          xnu-bringup/checkpoint-54-avb-ufs-system-v2/device-test-state.json
          xnu-bringup/checkpoint-54-avb-ufs-system-v2/device-console-ramoops.txt
Recovery: dual-slot/RECOVERY.txt
'''
(P/'CURRENT-STATUS.txt').write_text(status)
plan=json.loads((P/'storage-loader/install-plan/installed-status.json').read_text())
recovery=f'''CUBOT KINGKONG 9 / V33 - recovery state (2026-12-05)

Normal rooted Android A restored and booted after the timed iOS userspace test.
Stock Android B booted after the storage installation and its boot hash was
verified again after the experiment. Physical-key Fastboot entry is verified.
Both slots share read-only Android system bytes; B is not a full system backup.

From workspace root, when the phone is already in Fastboot, select Android B:
  .\\.tools\\platform-tools\\fastboot.exe -s DEVICE_PRIVATE_VALUE set_active b
Check success, then:
  .\\.tools\\platform-tools\\fastboot.exe -s DEVICE_PRIVATE_VALUE reboot

To restore normal rooted A from Fastboot:
  .\\.tools\\platform-tools\\fastboot.exe -s DEVICE_PRIVATE_VALUE flash boot_a "kingkong9-assessment/root-preparation/kingkong9-v33-magisk-boot.img"
Check success, then set_active a and reboot using the same fastboot executable.
Rooted A SHA256: 457d49733df628a5282e2b5c33d67f229972469fb2eb8c7b50b56f0dac6dea6d
Stock B SHA256: a0ec206b071258e35348ccd044de4a45dedb1c596aaf5807b5adfb2243ee2e2f

CURRENT super prefix (first 1 MiB, not a complete super backup):
  ../storage-loader/metadata-proposal/super-prefix-proposed.bin
  SHA256 {s['verified_super_sha256']}
The darwin mapping and bundle ARE installed. The older file in this directory,
super-prefix-proposed.bin, is now the ROLLBACK state, not the current prefix.

Optional metadata rollback, only after normal rooted A is running:
  python kingkong9-assessment/{plan['rollback_available']}
This restores pre-install LP metadata and leaves unreferenced bundle bytes.
Do not flash the raw APFS or Mach-O files to Android boot partitions.
'''
(P/'dual-slot/RECOVERY.txt').write_text(recovery)
print(json.dumps(proven,indent=2))
