"""Host-only ROM DMA fixture; cannot certify a phone image."""
from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent
source=p/'test_wlan_rom.c'
headers=p.parents[1]/'xnu-kernel-mtk-helio/loader'
files=[source]+[headers/('kingkong9_wifi_'+name+'.h') for name in
    ['wlan_rom','wlan_protocol','wlan_state','supplies']]
s=str(source).replace('\\','/');exe='/tmp/kingkong9-test-wlan-rom'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror',
    '/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS WLAN ROM scenario ')==14
(p/'wlan-rom-host-tests.txt').write_bytes(r.stdout)
(p/'wlan-rom-host-tests.json').write_text(json.dumps(dict(passed=True,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    native_hardware_test=False,integrated_in_boot_image=False,
    cases=['two version queries','ownership timeout','foreign ring','sleep protection timeout',
           'register write dropped','TX timeout','RX timeout','wrong reply address','short RX',
           'unexpected version','cleanup remains busy','reset recovers busy DMA','backup corruption','stale high DMA address']),indent=2)+'\n')
print(r.stdout.decode(),end='')
