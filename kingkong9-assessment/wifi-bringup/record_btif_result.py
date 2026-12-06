"""Record actual WMT query evidence after verified Android restoration."""
from pathlib import Path
import hashlib,json,sys,re
p=Path(__file__).resolve().parent
revision=sys.argv[1]
assert re.fullmatch(r'wifi-btif-v[0-9]+',revision)
trial=p.parent/'xnu-bringup'/('checkpoint-20-avb-'+revision)
s=json.loads((trial/'device-test-state.json').read_text());r=json.loads((trial/'wifi-btif-result.json').read_text())
assert all(s.get(k) for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
assert r['image_sha256']==s['image_sha256']
assert hashlib.sha256((trial/'device-console-ramoops.txt').read_bytes()).hexdigest()==r['log_sha256']
out=dict(revision=revision,image_sha256=s['image_sha256'],mcu_ready=s['wifi_mcu_ready_verified'],
    wmt_query_verified=s['wifi_wmt_query_verified'],btif_restored=bool(r.get('restored')),
    rx_bytes=r.get('rx_count'),full_5_mib_emi_restored=s['wifi_firmware_copy_verified'],
    normal_rooted_a_restored=True,boot_b_hash_verified=True,shared_super_prefix_verified=True,
    wifi_functional=False,radio_function_enabled=False)
(p/(revision+'-native-status.json')).write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))
