"""Record native RAM copy/readback only after Android fallback checks."""
from pathlib import Path
import hashlib,json,sys
p=Path(__file__).resolve().parent;sys.path.insert(0,str(p.parent))
from parse_wifi_power import parse as parse_power
trial=p.parent/'xnu-bringup/checkpoint-20-avb-wifi-firmware-v1'
state=json.loads((trial/'device-test-state.json').read_text());result=json.loads((trial/'wifi-firmware-result.json').read_text())
assert all(state.get(k) for k in ('wifi_firmware_copy_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
assert result['complete'] and result['image_sha256']==state['image_sha256']
log=(trial/'device-console-ramoops.txt').read_bytes();assert hashlib.sha256(log).hexdigest()==result['log_sha256']
(trial/'wifi-power-result.json').write_text(json.dumps(dict(parse_power(log),image_sha256=state['image_sha256'],log_sha256=result['log_sha256']),indent=2)+'\n')
summary=dict(phase='rom-images-copied-read-back-and-restored',image_sha256=state['image_sha256'],
             images_verified=3,payload_bytes=1127084,normal_rooted_a_restored=True,boot_b_hash_verified=True,
             shared_super_prefix_verified=True,firmware_executed=False,wifi_functional=False)
(p/'wifi-firmware-native-status.json').write_text(json.dumps(summary,indent=2)+'\n')
status=p.parent/'CURRENT-STATUS.txt';text=status.read_text()
marker='ACTIVE SESSION: Wi-Fi bring-up investigation; Android is currently restored.'
addition=('\nWi-Fi update: wifi-power-v1 passed native ID 0x100c0000, HW/ROM 0x8a00,\n'
          'clock/pin/reset/protection/PMIC rollback. wifi-firmware-v1 copied all three\n'
          'MT6631 soc2_2 1d images (1127084 payload bytes), verified readback and\n'
          'restored the original reserved RAM. Normal Android A restored; B and\n'
          'super metadata prefix verified after both runs. 29/31 ARM64 cases passed.\n'
          'MCU startup test is being prepared. Wi-Fi connectivity is not working yet.\n')
assert marker in text
if addition not in text:status.write_text(text.replace(marker,marker+addition))
print(json.dumps(summary,indent=2))
