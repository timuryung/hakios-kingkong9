from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent
source=p/'test_wmt.c'
headers=[p.parents[1]/'xnu-kernel-mtk-helio/loader'/name for name in
         ('kingkong9_wifi_wmt.h','kingkong9_wifi_stp.h','kingkong9_wifi_btif.h')]
s=str(source).replace('\\','/')
exe='/tmp/kingkong9-test-wmt'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror','/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==12
(p/'wmt-host-tests.txt').write_bytes(r.stdout)
(p/'wmt-host-tests.json').write_text(json.dumps(dict(passed=True,
    source_sha256={h.name:hashlib.sha256(h.read_bytes()).hexdigest() for h in [source,*headers]},
    native_hardware_test=False,integrated_in_boot_image=False,
    cases=['full-mode negotiation','set TX failure','set timeout','set rejected',
    'query TX failure','query timeout','bad header checksum','bad CRC','wrong mode','ACK TX failure',
    'unacknowledged query','out-of-order reply']),indent=2)+'\n')
print(r.stdout.decode(),end='')
