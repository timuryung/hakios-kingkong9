from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent;source=p/'test_wlan_protocol.c'
header=p.parents[1]/'xnu-kernel-mtk-helio/loader/kingkong9_wifi_wlan_protocol.h'
s=str(source).replace('\\','/');exe='/tmp/kingkong9-test-wlan-protocol'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror',
    '/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==6
(p/'wlan-protocol-host-tests.txt').write_bytes(r.stdout)
(p/'wlan-protocol-host-tests.json').write_text(json.dumps(dict(passed=True,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [source,header]},
    native_hardware_test=False,integrated_in_boot_image=False,
    cases=['query golden bytes and guards','short output and address allowlist','RXD20, padding and truncation',
           'declared lengths','type, ID, sequence, register','old RXD16 rejection']),indent=2)+'\n')
print(r.stdout.decode(),end='')
