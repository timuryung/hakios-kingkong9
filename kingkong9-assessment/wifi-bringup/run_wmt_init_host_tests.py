from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent;source=p/'test_wmt_init.c'
s=str(source).replace('\\','/');exe='/tmp/kingkong9-test-wmt-init'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror','/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==10
headers=[p.parents[1]/'xnu-kernel-mtk-helio/loader'/n for n in
         ('kingkong9_wifi_init.h','kingkong9_wifi_init_commands.h','kingkong9_wifi_wmt.h','kingkong9_wifi_stp.h')]
(p/'wmt-init-host-tests.txt').write_bytes(r.stdout)
(p/'wmt-init-host-tests.json').write_text(json.dumps(dict(passed=True,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [source,*headers]},
    native_hardware_test=False,cases=['ten commands and sequence wrap','first TX failure','ADIE rejected',
    'calibration timeout','ACK TX failure','late reply CRC failure','wrong peer ACK','extended ADIE reply',
    'oversized calibration packet capture','continuous data bounded at512bytes']),indent=2)+'\n')
print(r.stdout.decode(),end='')
