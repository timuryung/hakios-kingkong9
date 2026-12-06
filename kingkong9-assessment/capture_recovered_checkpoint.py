"""Capture a candidate that booted despite a transport error; no device writes."""
import argparse,hashlib,json,subprocess
from pathlib import Path
ap=argparse.ArgumentParser(); ap.add_argument('--checkpoint',type=int,required=True); a=ap.parse_args()
root=Path(__file__).resolve().parent.parent
out=root/f'kingkong9-assessment/xnu-bringup/checkpoint-{a.checkpoint}-avb'
state=json.loads((out/'device-test-state.json').read_text())
build=json.loads((out/'build-verification.json').read_text())
assert state['candidate_flashed'] and state['image_sha256']==build['image_sha256']
adb=[str(root/'.tools/platform-tools/adb.exe'),'-s','DEVICE_PRIVATE_VALUE']
def call(*cmd): return subprocess.run(adb+list(cmd),capture_output=True,check=True,timeout=90).stdout
def su(cmd): return call('exec-out','su','-c',cmd)
props=call('shell','getprop ro.boot.slot_suffix; getprop sys.boot_completed; getprop ro.boot.veritymode').decode().splitlines()
assert props[:2]==['_a','1'] and b'uid=0(root)' in su('id')
assert su('sha256sum /dev/block/by-name/boot_a').decode().split()[0]==build['image_sha256']
log=su('cat /sys/fs/pstore/console-ramoops-0')
(out/'device-console-ramoops.txt').write_bytes(log)
(out/'device-dmesg.txt').write_bytes(su('dmesg'))
(out/'after-probe-pl-lk.txt').write_bytes(su('cat /proc/pl_lk'))
state.update(after_probe=props,requested_xnu_checkpoint_seen=(f'XNU returned: reason=0x0000000000000002 code=0x{a.checkpoint:016x}'.encode() in log),
    probe_marker_seen=b'HAKIOS XNU early checkpoint probe' in log,flashed_bytes_verified=True,
    reboot_transport_error_but_android_returned=True)
(out/'device-test-state.json').write_text(json.dumps(state,indent=2)+'\n')
print(log.decode(errors='replace'))
