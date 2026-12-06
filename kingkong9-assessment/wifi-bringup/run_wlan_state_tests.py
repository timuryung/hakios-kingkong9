from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent;source=p/'test_wlan_state.c'
headers=[p.parents[1]/'xnu-kernel-mtk-helio/loader'/n for n in ('kingkong9_wifi_wlan_state.h','kingkong9_wifi_supplies.h')]
s=str(source).replace('\\','/');exe='/tmp/kingkong9-test-wlan-state'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror',
    '/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==7
(p/'wlan-state-host-tests.txt').write_bytes(r.stdout)
(p/'wlan-state-host-tests.json').write_text(json.dumps(dict(passed=True,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [source,*headers]},
    native_hardware_test=False,integrated_in_boot_image=False,
    cases=['firmware ownership restored','already driver-owned','invalid register','ownership timeout',
           'busy DMA','foreign ring count','failed ownership restoration']),indent=2)+'\n')
print(r.stdout.decode(),end='')
