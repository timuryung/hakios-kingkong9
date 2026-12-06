from pathlib import Path
import hashlib, json, subprocess
p=Path(__file__).resolve().parent
source=p/'test_wlan_capability_protocol.c'
headers=p.parents[1]/'xnu-kernel-mtk-helio/loader'
files=[source,headers/'kingkong9_wifi_capability_protocol.h',headers/'kingkong9_wifi_wlan_protocol.h']
s=source.as_posix(); exe='/tmp/kingkong9-test-wlan-capability-protocol'
subprocess.run(['wsl','-e','gcc','-std=c11','-O2','-Wall','-Wextra','-Werror',
               '-fsanitize=address,undefined','/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==4
(p/'wlan-capability-protocol-host-tests.txt').write_bytes(r.stdout)
(p/'wlan-capability-protocol-host-tests.json').write_text(json.dumps(dict(passed=True,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    groups=4, sanitizers=['address','undefined'], native_hardware_test=False,
    integrated_in_boot_image=False),indent=2)+'\n')
print(r.stdout.decode(),end='')
