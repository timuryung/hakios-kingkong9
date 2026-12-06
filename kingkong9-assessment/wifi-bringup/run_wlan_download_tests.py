"""Host-only bounded firmware pipeline; never a hardware/flash certificate."""
from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent;headers=p.parents[1]/'xnu-kernel-mtk-helio/loader'
records=[]
for name,count in [('stream',4),('',14)]:
    suffix='_'+name if name else ''
    source=p/('test_wlan_download'+suffix+'.c');s=str(source).replace('\\','/')
    exe='/tmp/kingkong9-test-wlan-download'+suffix
    subprocess.run(['wsl','-e','clang','-std=c11','-O2','-Wall','-Wextra','-Werror',
        '/mnt/'+s[0].lower()+s[2:],'-o',exe],check=True,timeout=60)
    cmd=['wsl','-e',exe]
    if not name:
        data=str(p/'wlan-download-payload.bin').replace('\\','/')
        cmd.append('/mnt/'+data[0].lower()+data[2:])
    result=subprocess.run(cmd,capture_output=True,check=True,timeout=30)
    assert result.stdout.count(b'PASS')==count
    (p/('wlan-download'+suffix+'-host-tests.txt')).write_bytes(result.stdout)
    records.append(dict(name=name or 'firmware',groups=count,passed=True,
                        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest()))
    print(result.stdout.decode(),end='')
files=[headers/('kingkong9_wifi_'+n+'.h') for n in
       ['download','download_stream','download_protocol','wlan_rom','wlan_protocol','wlan_state','supplies']]
files += [p/'wlan-download-payload.bin',p/'wlan-download-plan.json']
(p/'wlan-download-host-tests.json').write_text(json.dumps(dict(passed=True,tests=records,
    sources={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    native_hardware_test=False,integrated_in_boot_image=False),indent=2)+'\n')
