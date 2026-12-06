from pathlib import Path
import hashlib,json,re,sys
p=Path(__file__).resolve().parent;revision=sys.argv[1]
assert re.fullmatch(r'wifi-rom-v[0-9]+',revision)
trial=p.parent/'xnu-bringup'/('checkpoint-20-avb-'+revision)
s=json.loads((trial/'device-test-state.json').read_text())
r=json.loads((trial/'wifi-wlan-rom-result.json').read_text())
assert all(s.get(k) for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
assert r['image_sha256']==s['image_sha256']
assert hashlib.sha256((trial/'device-console-ramoops.txt').read_bytes()).hexdigest()==r['log_sha256']
f=r['fields']
out=dict(revision=revision,image_sha256=s['image_sha256'],log_sha256=r['log_sha256'],
    wmt_initialized=s.get('wifi_wmt_initialized_verified',False),
    wlan_idle_baseline=s.get('wifi_wlan_idle_baseline',False),
    wlan_rom_verified=s.get('wifi_wlan_rom_verified',False),
    wlan_reserved_ram_restored=s.get('wifi_wlan_reserved_ram_restored',False),
    fields=f,full_5_mib_emi_restored=s.get('wifi_firmware_copy_verified',False),
    normal_rooted_a_restored=True,boot_b_hash_verified=True,shared_super_prefix_verified=True,
    main_wlan_firmware_loaded=False,wifi_functional=False)
(p/(revision+'-native-status.json')).write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))
