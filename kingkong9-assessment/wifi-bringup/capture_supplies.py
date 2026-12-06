"""Read Android's named regulator interfaces; no register/radio/profile writes."""
from pathlib import Path
import hashlib,json,subprocess
p=Path(__file__).resolve().parent
adb=p.parent.parent/'.tools/platform-tools/adb.exe'
cmd='for d in /sys/class/regulator/regulator.*; do n=$(cat $d/name 2>/dev/null); case $n in *vcn*) echo $d $n; cat $d/microvolts $d/state $d/status 2>/dev/null;; esac; done'
data=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',cmd],check=True,capture_output=True,timeout=30).stdout
assert b'vcn18\n1800000' in data and b'vcn33_bt\n3300000' in data,data
(p/'android-supplies.txt').write_bytes(data)
(p/'android-supplies-provenance.json').write_text(json.dumps({'command':cmd,'sha256':hashlib.sha256(data).hexdigest(),'read_only':True},indent=2)+'\n')
print(data.decode())
