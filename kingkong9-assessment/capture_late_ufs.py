"""Collect a late Android return on A or stock B without changing the phone."""
import argparse,json,re,subprocess
from pathlib import Path
from parse_ufs_evidence import parse
ap=argparse.ArgumentParser();ap.add_argument('--revision',required=True);args=ap.parse_args()
assert re.fullmatch(r'[a-z0-9-]+',args.revision)
P=Path(__file__).resolve().parent
OUT=P/'xnu-bringup'/('checkpoint-53-avb-'+args.revision)
ADB=P.parent/'.tools/platform-tools/adb.exe'
def adb(*cmd):
    r=subprocess.run([str(ADB),'-s','DEVICE_PRIVATE_VALUE',*cmd],capture_output=True,timeout=60)
    assert r.returncode==0,r.stderr.decode(errors='replace')
    return r.stdout
props=adb('shell','getprop ro.boot.slot_suffix; getprop sys.boot_completed; getprop ro.boot.veritymode').decode().splitlines()
assert len(props)>=3 and props[0] in ('_a','_b') and props[1]=='1',props
log=adb('shell','cat /sys/fs/pstore/console-ramoops-0')
assert log.startswith(b'HAKIOS XNU early checkpoint probe'), 'No probe log; do not infer a result'
(OUT/'late-device-console-ramoops.txt').write_bytes(log)
state=json.loads((OUT/'device-test-state.json').read_text())
build=json.loads((OUT/'build-verification.json').read_text())
state['late_android_return']=props;state['fallback_b_booted']=props[0]=='_b'
state.update(parse(log,build))
state['late_pstore_observation']=True
if props[0]=='_a':
    root=adb('exec-out','su','-c','id')
    if b'uid=0(root)' in root:
        sha=adb('exec-out','su','-c','sha256sum /dev/block/by-name/boot_a').decode().split()[0]
        state['late_boot_a_sha256']=sha
        (OUT/'late-device-dmesg.txt').write_bytes(adb('exec-out','su','-c','dmesg'))
        assert sha==build['image_sha256'],'Late log needs review: installed boot image changed'
state['ufs_failure']=('Native read halted with failed controller restoration; see failure stage and registers.'
    if state.get('ufs_native_read_result',[0])[0]==100 else None)
(OUT/'device-test-state.json').write_text(json.dumps(state,indent=2)+'\n')
print(json.dumps(state,indent=2))
