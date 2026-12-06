from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent
def wslpath(path):
    s=str(path.resolve()).replace('\\','/')
    return '/mnt/'+s[0].lower()+s[2:]
source=p/'test_btif.c';header=p.parents[1]/'xnu-kernel-mtk-helio/loader/kingkong9_wifi_btif.h'
exe='/tmp/kingkong9-test-btif'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror',wslpath(source),'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==16
(p/'btif-host-tests.txt').write_bytes(r.stdout)
(p/'btif-host-tests.json').write_text(json.dumps(dict(passed=True,driver_sha256=hashlib.sha256(header.read_bytes()).hexdigest(),
    test_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),compiler='WSL clang -std=c11 -O2 -Wall -Wextra -Werror',
    native_hardware_test=False,cases=['reply','clock-drop','config-drop','tx-busy','no-reply','wrong-mode','oversize',
    'junk-and-ack-before-reply','truncated','mcu-not-ready','clock-on-idle','wrong-task','irq-owned','rx-pending','dma-owned','junk-and-frame-limits']),indent=2)+'\n')
print('BTIF host tests: 15 driver scenarios and parser limits passed; no phone access.')
