"""Copy this phone's vendor Wi-Fi firmware/modules for offline port analysis."""
import hashlib,json,subprocess
from pathlib import Path
p=Path(__file__).resolve().parent
capture=Path((p/'latest-android-capture.txt').read_text().strip())
adb=p.parent.parent/'.tools/platform-tools/adb.exe'
out=capture/'firmware';out.mkdir(exist_ok=True)
paths=[]
for line in (capture/'firmware-files.txt').read_text().splitlines():
    name=Path(line).name
    if (line.startswith('/vendor/firmware/') and (name.startswith(('soc2_2_','WIFI_RAM_CODE_soc2_2_')) or name=='WMT_SOC.cfg')) or name in ('wlan_drv_gen4m_6789.ko','wmt_drv.ko'):
        paths.append(line)
assert len(paths)==11,paths
result=[]
for path in paths:
    command=[str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c']
    expected=subprocess.run(command+['sha256sum '+path],capture_output=True,check=True,timeout=30).stdout.decode().split()[0]
    data=subprocess.run(command+['cat '+path],capture_output=True,check=True,timeout=45).stdout
    digest=hashlib.sha256(data).hexdigest()
    assert digest==expected and len(data)>0,path
    name=Path(path).name;(out/name).write_bytes(data)
    result.append({'device_path':path,'file':name,'bytes':len(data),'sha256':digest,'device_hash_matches':True})
(out/'manifest.json').write_text(json.dumps(result,indent=2)+'\n')
print('Saved',len(result),'vendor firmware/configuration/module files; all phone SHA256 hashes matched.')
