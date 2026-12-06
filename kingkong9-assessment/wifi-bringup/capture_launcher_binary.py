"""Capture only the vendor connectivity executable for offline inspection."""
from pathlib import Path
import hashlib,json,struct,subprocess
p=Path(__file__).resolve().parent;adb=p.parents[1]/'.tools/platform-tools/adb.exe'
def root(cmd):
    r=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',cmd],capture_output=True,timeout=30)
    assert r.returncode==0,r.stderr.decode(errors='replace')
    return r.stdout
src='/vendor/bin/wmt_launcher';data=root('cat '+src)
assert data[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',data,18)[0]==183
assert 1024<len(data)<2*1024*1024
digest=hashlib.sha256(data).hexdigest();assert root('sha256sum '+src).decode().split()[0]==digest
(p/'wmt_launcher').write_bytes(data)
out=dict(source=src,sha256=digest,bytes=len(data),executed=False)
(p/'android-launcher-binary.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
