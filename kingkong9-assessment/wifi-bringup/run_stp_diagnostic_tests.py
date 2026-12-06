from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent;source=p/'test_stp_diagnostic.c'
headers=[p.parents[1]/'xnu-kernel-mtk-helio/loader'/n for n in ('kingkong9_wifi_stp_diagnostic.h','kingkong9_wifi_stp.h')]
s=str(source).replace('\\','/');exe='/tmp/kingkong9-test-stp-diagnostic'
subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror',
    '/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
r=subprocess.run(['wsl','-e',exe],capture_output=True,check=True,timeout=30)
assert r.stdout.count(b'PASS')==4
(p/'stp-diagnostic-host-tests.txt').write_bytes(r.stdout)
(p/'stp-diagnostic-host-tests.json').write_text(json.dumps(dict(passed=True,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [source,*headers]},
    native_hardware_test=False,integrated_in_boot_image=False,
    enable_only_after_native_info_task_capture=True,
    cases=['INFO leaves WMT sequence/ACK intact','assertion, malformed and oversize rejection',
           '2048-byte boundary and incomplete trailer','normal WMT CRC retained']),indent=2)+'\n')
print(r.stdout.decode(),end='')
