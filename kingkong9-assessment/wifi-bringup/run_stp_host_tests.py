from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent
source=p/'test_stp.c'
header=p.parents[1]/'xnu-kernel-mtk-helio/loader/kingkong9_wifi_stp.h'
s=str(source).replace('\\','/')
exe='/tmp/kingkong9-test-stp'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror','/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==4
(p/'stp-host-tests.txt').write_bytes(r.stdout)
(p/'stp-host-tests.json').write_text(json.dumps(dict(passed=True,
    driver_sha256=hashlib.sha256(header.read_bytes()).hexdigest(),
    test_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
    native_hardware_test=False,integrated_in_boot_image=False,
    cases=['CRC-16/ARC known vector','sequence wraparound and duplicate suppression',
    'checksum/CRC and out-of-order rejection','ACK frames','all partial-frame lengths',
    'oversized frame rejection','encode argument limits','junk before frame']),indent=2)+'\n')
print(r.stdout.decode(),end='')
