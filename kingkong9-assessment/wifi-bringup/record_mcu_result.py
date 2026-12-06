"""Record actual MCU outcome, including failed startup, only after restoration."""
from pathlib import Path
import hashlib,json,sys
p=Path(__file__).resolve().parent
revision=sys.argv[1]
assert revision in ('wifi-mcu-v1','wifi-mcu-v2','wifi-mcu-v3')
trial=p.parent/'xnu-bringup'/('checkpoint-20-avb-'+revision)
s=json.loads((trial/'device-test-state.json').read_text());r=json.loads((trial/'wifi-mcu-result.json').read_text())
assert all(s.get(k) for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
assert r['image_sha256']==s['image_sha256']
assert hashlib.sha256((trial/'device-console-ramoops.txt').read_bytes()).hexdigest()==r['log_sha256']
out=dict(revision=revision,image_sha256=s['image_sha256'],ready=s['wifi_mcu_ready_verified'],
         final_com=hex(r['com']),final_pc=hex(r['pc']),reset_verified=bool(r['reset']),
         startup_registers_restored=bool(r['restored']),full_5_mib_emi_restored=s['wifi_firmware_copy_verified'],
         normal_rooted_a_restored=True,boot_b_hash_verified=True,shared_super_prefix_verified=True,
         wmt_communication_verified=False,wifi_functional=False)
(p/(revision+'-native-status.json')).write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))
