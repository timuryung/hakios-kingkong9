"""Read-only Wi-Fi hardware inventory after verified normal Android restoration.
Does not change radio state or read saved networks/passwords/calibration stores.
"""
from pathlib import Path
import datetime,hashlib,json,re,subprocess
here=Path(__file__).resolve().parent
root=here.parent.parent
state=json.loads((here.parent/'xnu-bringup/checkpoint-54-avb-ufs-system-gpu-v9/device-test-state.json').read_text())
assert all(state.get(k) for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
adb=root/'.tools/platform-tools/adb.exe'
def run(command):
    p=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',command],capture_output=True,timeout=45)
    assert p.returncode==0,(command,p.stderr.decode(errors='replace'))
    return p.stdout
assert b'uid=0(root)' in run('id')
assert run('getprop ro.boot.slot_suffix').strip()==b'_a'
out=here/('android-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
out.mkdir(exist_ok=False)
commands={
 'modules.txt':'cat /proc/modules',
 'iomem.txt':'cat /proc/iomem',
 'firmware-files.txt':'find /vendor/firmware /vendor/etc/firmware /vendor/lib/modules /vendor_dlkm/lib/modules -maxdepth 2 -type f 2>/dev/null; true',
 'wlan-device.txt':'cat /sys/class/net/wlan0/device/uevent 2>/dev/null; readlink -f /sys/class/net/wlan0/device/driver; settings get global wifi_on',
 'device-tree.dtb':'cat /sys/firmware/fdt',
}
manifest={}
for name,command in commands.items():
    data=run(command);(out/name).write_bytes(data)
    manifest[name]={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'command':command}
# Select hardware identity/initialization only; never collect saved Wi-Fi profiles.
props=run('getprop').decode(errors='replace').splitlines()
props=[line for line in props if re.match(r'\[(ro\.|vendor\.)',line) and re.search(r'wifi|wlan|conn|combo|663|6789',line,re.I)]
(out/'hardware-properties.txt').write_text('\n'.join(props)+'\n')
lines=run('dmesg').decode(errors='replace').splitlines()
lines=[line for line in lines if re.search(r'consys|\[WMT|\[STP|WIFI_RAM_CODE|soc[123]_.*(bin|ver)|wlan.*(chip|firmware|emi)',line,re.I)
       and not re.search(r'ssid|pass(word|phrase)|psk|\bkey\b',line,re.I)]
(out/'connectivity-init.txt').write_text('\n'.join(lines)+'\n')
(out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
(here/'latest-android-capture.txt').write_text(str(out)+'\n')
print(str(out))
print('Read-only inventory saved; no Wi-Fi state or credentials changed.')
print('Connectivity modules:',*[line.split()[0] for line in (out/'modules.txt').read_text().splitlines() if re.search(r'wlan|wmt|conn|btif',line,re.I)])
print('Firmware names:',*[Path(line).name for line in (out/'firmware-files.txt').read_text().splitlines() if re.search(r'wifi|wmt|soc[123]_',line,re.I)])
