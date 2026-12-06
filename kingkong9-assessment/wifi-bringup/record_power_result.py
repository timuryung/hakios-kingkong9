"""Record power/ID proof only after Android restoration and fallback checks."""
from pathlib import Path
import hashlib,json,sys
p=Path(__file__).resolve().parent;sys.path.insert(0,str(p.parent))
from parse_wifi_supplies import parse as parse_supplies
trial=p.parent/'xnu-bringup/checkpoint-20-avb-wifi-power-v1'
state=json.loads((trial/'device-test-state.json').read_text());result=json.loads((trial/'wifi-power-result.json').read_text())
assert all(state.get(k) for k in ('wifi_domain_cycle_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
assert result['complete'] and result['image_sha256']==state['image_sha256']
log=(trial/'device-console-ramoops.txt').read_bytes()
assert hashlib.sha256(log).hexdigest()==result['log_sha256']
# A supply-only parser cannot say whether the optional domain probe ran.
supplies=parse_supplies(log)
(trial/'wifi-supplies-result.json').write_text(json.dumps(dict(supplies,image_sha256=state['image_sha256'],log_sha256=result['log_sha256']),indent=2)+'\n')
summary=dict(phase='domain-id-and-rollback-proven-android-restored',image_sha256=state['image_sha256'],
             native_id=result['id'],hardware_version=result['hw'],rom_version=result['fw'],
             normal_rooted_a_restored=True,boot_b_hash_verified=True,shared_super_prefix_verified=True,
             firmware_executed=False,wifi_functional=False)
(p/'wifi-power-native-status.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
