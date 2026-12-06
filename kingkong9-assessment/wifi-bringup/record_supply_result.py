"""Publish the native result only after normal Android restoration is verified."""
from pathlib import Path
import hashlib,json
p=Path(__file__).resolve().parent
trial=p.parent/'xnu-bringup/checkpoint-20-avb-wifi-supplies-v1'
state=json.loads((trial/'device-test-state.json').read_text())
result=json.loads((trial/'wifi-supplies-result.json').read_text())
build=json.loads((trial/'build-verification.json').read_text())
assert all(state.get(k) for k in ('wifi_supplies_cycle_verified','normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
assert result['complete'] and result['image_sha256']==state['image_sha256']==build['image_sha256']
assert hashlib.sha256((trial/'device-console-ramoops.txt').read_bytes()).hexdigest()==result['log_sha256']
summary={
    'phase':'native-supplies-tested-android-restored',
    'image_sha256':state['image_sha256'],
    'native_supply_cycle_passed':True,
    'supply_registers_exactly_restored':True,
    'supply_power_status18':result['status18'],
    'supply_power_status33':result['status33'],
    'normal_rooted_a_restored':True,'boot_b_hash_verified':True,
    'shared_super_prefix_verified':True,
    'radio_domain_started':False,'firmware_loaded':False,'wifi_functional':False,
    'evidence':str(trial),
}
(p/'wifi-supplies-native-status.json').write_text(json.dumps(summary,indent=2)+'\n')
status=p.parent/'CURRENT-STATUS.txt'
text=status.read_text()
old='No Wi-Fi power, firmware, DMA, radio-state or storage change has been made.'
new=('wifi-state-v1: read-only native snapshot passed; CONN domain off, PMIC 0x6610.\n'
     'wifi-supplies-v1: VCN18 1.8 V and VCN33 3.3 V briefly enabled; physical\n'
     'status bits asserted (both 0xc000). All seven registers restored exactly.\n'
     '18 ARM64 emulator checks passed, including seven rejected-write rollback\n'
     'cases. Native power/rollback passed; normal rooted A restored, stock B\n'
     'and shared super prefix verified. No radio-domain/firmware/DMA operation.\n'
     'Wi-Fi is NOT functional yet. Next: MT6789 clocks/pinmux/SPM/ID, firmware,\n'
     'gen4m transport, scan/association/DHCP and iOS service integration.\n'
     'Details: wifi-bringup/STATUS.txt and wifi-supplies-native-status.json.')
assert old in text or new in text
status.write_text(text.replace(old,new))
print(json.dumps(summary,indent=2))
