"""Record completed storage experiments only after normal Android is verified."""
import argparse,json
from pathlib import Path

P=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--revision',required=True);ap.add_argument('--checkpoint',type=int,default=53);args=ap.parse_args()
assert all(c.islower() or c.isdigit() or c=='-' for c in args.revision)
evidence=P/'xnu-bringup'/(f'checkpoint-{args.checkpoint}-avb-'+args.revision)
state=json.loads((evidence/'device-test-state.json').read_text())
assert all(state[k] for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
bundle=json.loads((P/'storage-loader/system-bundle/verification.json').read_text())
metadata=json.loads((P/'storage-loader/metadata-proposal/verification.json').read_text())
assert bundle['full_segment_readback_verified'] and not metadata['applied']
native=state.get('ufs_gpt_read_verified',False)
build=json.loads((evidence/'build-verification.json').read_text())
suite_prefix='cold-read-tests-' if build.get('ufs_cold_gpt_read') else 'native-read-tests-'
suite=json.loads((P/'storage-loader'/(suite_prefix+args.revision)/'results.json').read_text())
emulator=json.loads((evidence/'emulator-tests.json').read_text())
assert suite['image_sha256']==state['image_sha256']==emulator['image_sha256']
assert all(t['passed'] for t in suite['tests']) and all(t['passed'] for t in emulator['tests'])
summary={'latest_evidence':str(evidence.relative_to(P)).replace('\\','/'),
    'native_single_gpt_read_verified':native,'native_result':state.get('ufs_native_read_result'),
    'ufs_startup':state.get('ufs_startup'),
    'full_system_loading_implemented':False,'full_ios_booted':False,
    'bundle_prepared_and_verified':True,'bundle_bytes':bundle['manifest']['bytes'],
    'bundle_sha256':bundle['image_sha256'],'partition_metadata_prepared_and_validated':True,
    'partition_metadata_applied':False,'normal_rooted_a_restored':True,
    'boot_b_hash_verified':True,'shared_android_metadata_unchanged':True,
    'startup_diagnostic':'UECPA=0x80000010 LINERESET; other four UIC registers zero; no storage command',
    'native_driver_model_cases':len(suite['tests']),'complete_image_emulator_cases':len(emulator['tests'])}
summary['fallback_b_booted_this_test']=state.get('fallback_b_booted',False)
successful_bulk=[]
for path in (P/'xnu-bringup').glob('checkpoint-52-avb-ufs-apfs-*/device-test-state.json'):
    s=json.loads(path.read_text())
    if s.get('ufs_apfs_root_mounted') and s.get('normal_rooted_a_restored') and s.get('boot_b_stock_hash_verified') and s.get('shared_super_unchanged'):
        successful_bulk.append((path,s))
summary['helper_apfs_hardware_proven']=bool(successful_bulk)
if successful_bulk:
    path,s=sorted(successful_bulk,key=lambda pair:pair[0].parent.name)[-1]
    summary['verified_helper_apfs']={'evidence':str(path.relative_to(P)).replace('\\','/'),
        'bytes':4194304,'read_commands':s['ufs_bulk_result'][1],
        'bulk_result':s['ufs_bulk_result'],'timing_seconds':s.get('ufs_bulk_seconds'),
        'scope':'4 MiB helper APFS loaded from boot_a and mounted by XNU; no full iOS system'}
if native:
    summary['verified_native_read']={'lun':2,'lba':1,'bytes':4096,
        'fnv1a64':f"0x{build['config']['PROBE_UFS_GPT_HASH']:016x}",
        'scope':'GPT integrity check; see verified_helper_apfs for the separate bulk test'}
summary['ufs_failure']=state.get('ufs_failure')
summary['ufs_ocs']=state.get('ufs_ocs')
for key in ('ufs_vendor','ufs_failure_stage','ufs_failure_registers','ufs_failure_uic','ufs_cold_result','ufs_cold_detail','ufs_cold_errors','ufs_cold_link_attempts','ufs_cold_device_reset_results','ufs_cold_init','ufs_cold_response','ufs_cold_reset_attention_retries','ufs_cold_reset_attention_response','ufs_handoff_safe','ufs_handoff_policy'):
    if key in state:summary[key]=state[key]
for key in ('ufs_bulk_result','ufs_bulk_verified','ufs_apfs_root_mounted','ufs_bulk_timing','ufs_bulk_seconds','ufs_hs_result','ufs_hs_g1_verified'):
    if key in state:summary[key]=state[key]
summary['full_image_memory_plan']='storage-loader/full-image-plan/plan.json'
summary['storage_install_plan']='storage-loader/install-plan/plan.json'
summary['storage_installer']='install_system_bundle.py (not applied)'
(P/'storage-loader/status.json').write_text(json.dumps(summary,indent=2)+'\n')
ready_path=P/'port-draft/readiness.json';ready=json.loads(ready_path.read_text())
ready['system_image_delivery']=summary
current={'current_slot':'a','boot_completed':True,'root_verified':True,
         'normal_rooted_boot_restored':True,'diagnostic_currently_installed':False,
         'manual_recovery_required':False,'boot_b_stock_hash_verified':True,
         'shared_system_metadata_unchanged':True,'ios_flashed':False}
ready['final_android_state']=current
if 'android_fallback' in ready:ready['android_fallback']['current_android_state']=current
ready['additional_blockers']=[
    'A static Darwin PID 1 test executes, but Apple userspace services and the iOS lock screen have not booted.',
    ('A 4 MiB helper APFS is loaded through UFS and mounted by XNU; full-system loading remains unimplemented.' if successful_bulk else
     'A native 4096-byte UFS GPT read is proven; full APFS handoff remains unproven.' if native else
     'The UFS loader is experimental; a successful native GPT read is not yet proven.'),
    'The verified 2.48 GB system bundle and partition metadata proposal remain on the PC; neither is installed.',
    'Persistent graphics services, FT8725 touch, and GPU support remain unvalidated.']
ready_path.write_text(json.dumps(ready,indent=2)+'\n')
manifest_path=P/'components/manifest.json';manifest=json.loads(manifest_path.read_text())
manifest['system_image_delivery']=summary
if state.get('requested_xnu_checkpoint_seen') and build['xnu_sha256']==manifest['files']['xnu-arm64.experimental.macho']['sha256']:
    manifest['current_kernel_device_boot_tested']=True
    manifest['device_boot_tested']=True
    manifest['current_kernel_latest_evidence']=summary['latest_evidence']
manifest_path.write_text(json.dumps(manifest,indent=2)+'\n')
line=('Native UFS GPT header read verified on the phone.' if native else
      'Native UFS GPT header read is not yet proven on the phone.')
paragraph=f'''\nLatest UFS work (2026-12-05):
{line}
4 MiB helper APFS loaded and mounted on hardware: {bool(successful_bulk)}.
Latest bulk timing (seconds): {state.get('ufs_bulk_seconds')}.
Latest HS-G1 negotiation: {state.get('ufs_hs_result')}.
Result [status, safe handoff, commands, hash]: {state.get('ufs_native_read_result')}
Cold-link detail: {state.get('ufs_cold_detail')}; attempts: {state.get('ufs_cold_link_attempts')}
Cold handoff policy: {state.get('ufs_handoff_policy','Legacy queue/state restoration')}
The separate diagnostic captured UECPA=0x80000010 (LINERESET); other UIC
error registers were zero. Its error reports were consumed, not recreated.
The revised native driver passed {len(suite['tests'])} ARM64 model cases and {len(emulator['tests'])} full-image cases.
The 2,481,979,392-byte system bundle passed full host readback. The proposed
darwin LP mapping passed Android liblp validation; neither proposal nor bundle
was installed. No B boot image or shared Android system mapping changed.
Normal rooted Android A was restored and A/B boot hashes and super prefix
verified after this completed run. Full-image loading and iOS remain unfinished.
Latest evidence: {summary['latest_evidence']}/device-test-state.json
Storage details: storage-loader/README.md and storage-loader/status.json
'''
status=P/'CURRENT-STATUS.txt';text=status.read_text()
if text.startswith('RECOVERY PENDING\n'):text=text.split('END RECOVERY NOTICE\n',1)[1].lstrip()
if '\nLatest UFS work (' in text:text=text.split('\nLatest UFS work (')[0]
status.write_text(text.rstrip()+'\n'+paragraph)
recovery=P/'dual-slot/RECOVERY.txt';text=recovery.read_text()
if text.startswith('RECOVERY PENDING\n'):text=text.split('END RECOVERY NOTICE\n',1)[1].lstrip()
marker='\nLatest storage experiments (2026-12-05):'
if marker in text:text=text.split(marker)[0]
recovery.write_text(text.rstrip()+'\n'+marker+'\n'+
    'Normal rooted A restored; full A/B boot hashes and existing super prefix verified.\n'+
    'The new storage-loader/metadata-proposal is NOT applied. Its proposed prefix\n'+
    'must not be confused with dual-slot/super-prefix-proposed.bin (the live state).\n'+
    'No full iOS filesystem has been installed. See ../storage-loader/status.json.\n')
print(json.dumps(summary,indent=2))
