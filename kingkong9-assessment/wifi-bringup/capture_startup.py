"""Read only firmware-loading/power diagnostics; omit network names/credentials."""
from pathlib import Path
import subprocess,re,json,hashlib
p=Path(__file__).resolve().parent
adb=p.parents[1]/'.tools/platform-tools/adb.exe'
r=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c','dmesg'],capture_output=True,timeout=30)
assert r.returncode==0,r.stderr.decode(errors='replace')
patterns=r'RomPatch|\[Rom Patch\]|EmiOffset|go into idle loop|can not go into idle|CONSYS_EMI_MAPPING|PERISYS_MAPPING|soc2_2_ram_|CONSYS-HW-REG-CTRL|consys.*co.clock|CONNSYS.*[Rr]eset'
lines=[s for s in r.stdout.decode(errors='replace').splitlines() if re.search(patterns,s) and not re.search(r'ssid|password|psk=',s,re.I)]
data=('\n'.join(lines)+'\n').encode()
(p/'android-startup-filtered.txt').write_bytes(data)
(p/'android-startup-filtered.json').write_text(json.dumps({'source':'adb root dmesg, locally filtered to firmware/power lines','raw_log_saved':False,'lines':len(lines),'sha256':hashlib.sha256(data).hexdigest()},indent=2)+'\n')
print(data.decode())
