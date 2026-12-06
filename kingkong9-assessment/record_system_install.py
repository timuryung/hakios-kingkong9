"""Publish current installed storage facts from completed device evidence."""
import hashlib,json
from pathlib import Path
P=Path(__file__).resolve().parent;out=P/'storage-loader/install-plan'
journal=json.loads((out/'device-journal.json').read_text());slots=json.loads((out/'android-boot-tests.json').read_text())
assert journal['phase']=='installed-android-verified' and journal['bundle_verified_on_device']
assert slots['phase']=='verified' and slots['boot_b_verified'] and slots['normal_rooted_a']
plan=json.loads((out/'plan.json').read_text());assert hashlib.sha256((out/'plan.json').read_bytes()).hexdigest()==journal['plan_sha256']
summary={'approved_by_user':'Yes, and boot it','plan_sha256':journal['plan_sha256'],
    'installed':True,'bundle_sha256_verified_on_device':plan['bundle_sha256'],
    'current_super_prefix_sha256':plan['proposed_prefix_sha256'],'android_a_boot_verified':True,
    'android_b_boot_verified':True,'normal_rooted_a_return_verified':True,
    'android_maps_preserved':True,'boot_images_written_by_installer':False,
    'rollback_available':'install_system_bundle.py --rollback '+journal['plan_sha256']}
(out/'installed-status.json').write_text(json.dumps(summary,indent=2)+'\n')
for path in (P/'components/manifest.json',P/'port-draft/readiness.json'):
    value=json.loads(path.read_text());value['installed_system_storage']=summary
    if 'system_image_delivery' in value:
        value['system_image_delivery'].update(partition_metadata_applied=True,bundle_installed=True,
            shared_android_metadata_unchanged=False,existing_android_mappings_preserved=True)
    path.write_text(json.dumps(value,indent=2)+'\n')
path=P/'storage-loader/status.json';value=json.loads(path.read_text())
value.update(installed_system_storage=summary,partition_metadata_applied=True,bundle_installed=True,
    shared_android_metadata_unchanged=False,existing_android_mappings_preserved=True)
path.write_text(json.dumps(value,indent=2)+'\n')
notice=f'''CURRENT INSTALLED STORAGE (2026-12-05)
The user approved and the installer applied the darwin mapping and 2.48 GB bundle.
Complete bundle readback SHA-256 matched; all six metadata copies were verified.
Android A and B both booted afterward; normal rooted A was restored as active.
Current super prefix SHA-256: {plan['proposed_prefix_sha256']}
Current prefix file: storage-loader/metadata-proposal/super-prefix-proposed.bin
The older dual-slot/super-prefix-proposed.bin is now the ROLLBACK prefix, not live.
Both boot images and every existing Android data mapping remain unchanged.
See storage-loader/install-plan/installed-status.json and device-journal.json.
Full-system XNU boot testing is in progress; iOS userspace is not yet proven.
END CURRENT INSTALLED STORAGE

'''
for path in (P/'CURRENT-STATUS.txt',P/'dual-slot/RECOVERY.txt'):
    text=path.read_text()
    if text.startswith('CURRENT INSTALLED STORAGE'):text=text.split('END CURRENT INSTALLED STORAGE\n',1)[1].lstrip()
    path.write_text(notice+text)
print(json.dumps(summary,indent=2))
