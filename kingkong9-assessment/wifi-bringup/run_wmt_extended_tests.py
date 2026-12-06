from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent;source=p/'test_wmt_init.c'
headers=[p.parents[1]/'xnu-kernel-mtk-helio/loader'/n for n in ('kingkong9_wifi_init.h','kingkong9_wifi_stp.h')]
s=str(source).replace('\\','/');exe='/tmp/kingkong9-test-wmt-extended'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror',
    '-DPROBE_WIFI_INIT_EXTENDED=1','-DKWS_STP_ROOM=640',
    '/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==17
(p/'wmt-extended-host-tests.txt').write_bytes(r.stdout)
(p/'wmt-extended-host-tests.json').write_text(json.dumps(dict(passed=True,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [source,*headers]},
    native_hardware_test=False,cases=17,extra_cases=['558-byte calibration','bad inner length',
    'calibration rejected','large CRC failure','641-byte overflow','640-byte upper bound','large non-calibration rejected']),indent=2)+'\n')
print(r.stdout.decode(),end='')
