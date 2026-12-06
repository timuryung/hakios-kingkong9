"""Record native firmware-start evidence separately from network functionality."""
from pathlib import Path
import hashlib
import json
import re
import sys

p = Path(__file__).resolve().parent
revision = sys.argv[1]
assert re.fullmatch(r'wifi-download-v[0-9]+', revision)
trial = p.parent / 'xnu-bringup' / ('checkpoint-20-avb-' + revision)
state = json.loads((trial / 'device-test-state.json').read_text())
result = json.loads((trial / 'wifi-wlan-download-result.json').read_text())
build = json.loads((trial / 'build-verification.json').read_text())
assert all(state.get(k) for k in (
    'normal_rooted_a_restored', 'boot_b_stock_hash_verified', 'shared_super_unchanged'))
assert result['image_sha256'] == state['image_sha256'] == build['image_sha256']
log = (trial / 'device-console-ramoops.txt').read_bytes()
assert hashlib.sha256(log).hexdigest() == result['log_sha256']
sys.path.insert(0, str(p.parent))
from parse_wifi_wlan_download import parse
parsed = parse(log)
assert all(result[k] == parsed[k] for k in parsed)
ready = bool(parsed['complete'] and state.get('wifi_wlan_rom_verified'))
assert state.get('wifi_wlan_firmware_ready_verified', False) == ready
out = dict(
    revision=revision, image_sha256=state['image_sha256'], log_sha256=result['log_sha256'],
    main_wlan_firmware_ready_verified=ready,
    wmt_initialized=state.get('wifi_wmt_initialized_verified', False),
    wlan_rom_verified=state.get('wifi_wlan_rom_verified', False),
    wlan_reserved_ram_restored=state.get('wifi_wlan_reserved_ram_restored', False),
    full_5_mib_emi_restored=state.get('wifi_firmware_copy_verified', False),
    fields=parsed['fields'], replies=parsed['replies'],
    normal_rooted_a_restored=True, boot_b_hash_verified=True,
    shared_super_prefix_verified=True,
    wifi_functional=False, scan_verified=False, network_connection_verified=False)
(p / (revision + '-native-status.json')).write_text(json.dumps(out, indent=2) + '\n')
print(json.dumps(out, indent=2))
