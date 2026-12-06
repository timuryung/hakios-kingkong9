"""Read only the connectivity launcher's arguments, not network settings."""
from pathlib import Path
import subprocess,json
p=Path(__file__).resolve().parent
adb=p.parents[1]/'.tools/platform-tools/adb.exe'
def root(cmd):
    r=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',cmd],capture_output=True,timeout=20)
    assert r.returncode==0,(cmd,r.stderr.decode(errors='replace'))
    return r.stdout
ident=root('getprop ro.product.model').decode().strip();assert ident=='KINGKONG 9',ident
out=dict(model=ident,processes=[])
for item in root('pidof wmt_launcher').split():
    assert item.isdigit();pid=int(item)
    args=root(f'cat /proc/{pid}/cmdline').rstrip(b'\0').split(b'\0')
    out['processes'].append(dict(pid=pid,args=[a.decode(errors='replace') for a in args]))
(p/'android-launcher.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps(out,indent=2))
