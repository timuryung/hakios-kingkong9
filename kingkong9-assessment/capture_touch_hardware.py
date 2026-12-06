"""Read-only FT8725 and MT6789 wiring inventory. No I2C transactions or writes."""
import hashlib,json,subprocess,sys
from pathlib import Path
P=Path(__file__).resolve().parent;ROOT=P.parent
OUT=P/'touch-bringup';OUT.mkdir(exist_ok=True)
sys.path.insert(0,str(ROOT/'xnu-kernel-mtk-helio/tools'))
from devicetree import parse
capture=P/'runtime-captures/20261204T223502.580730Z/live.dtb'
nodes=dict(parse(capture.read_bytes()))
selected={k:{n:{'hex':v.hex(),'text':v.decode('ascii',errors='replace') if all(c==0 or 32<=c<127 for c in v) else None} for n,v in p.items()}
    for k,p in nodes.items() if k.startswith('/soc/i2c@11e00000') or 'touch' in k.lower() or 'focaltech' in k.lower()}
(OUT/'live-dt-wiring.json').write_text(json.dumps({'source_sha256':hashlib.sha256(capture.read_bytes()).hexdigest(),'nodes':selected},indent=2)+'\n')
commands={
    'input-devices':'cat /proc/bus/input/devices',
    'touch-device':'ls -lL /sys/bus/i2c/devices/0-0038; cat /sys/bus/i2c/devices/0-0038/name; cat /sys/bus/i2c/devices/0-0038/uevent',
    'driver-info':'cat /sys/bus/i2c/devices/0-0038/fts_driver_info',
    # fts_tpbuf_show was checked in the captured module: cached bytes only,
    # mutex + snprintf; it issues no I2C transaction or reset.
    'cached-touch-packet':'cat /sys/bus/i2c/devices/0-0038/fts_touch_point',
    'input-ranges':'getevent -lp /dev/input/event2',
    'i2c-interrupts':"cat /proc/interrupts | grep -i -E 'fts|touch|i2c'",
}
adb=ROOT/'.tools/platform-tools/adb.exe'
for name,cmd in commands.items():
    r=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',cmd],capture_output=True,timeout=20)
    assert r.returncode==0,(name,r.stderr)
    (OUT/(name+'.txt')).write_bytes(r.stdout)
r=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',
    'cat /vendor/lib/modules/focaltech_touch_ft8725.ko'],capture_output=True,timeout=20)
assert r.returncode==0 and r.stdout[:4]==b'\x7fELF',r.stderr
(OUT/'focaltech_touch_ft8725.ko').write_bytes(r.stdout)
(OUT/'driver-module.json').write_text(json.dumps({'source':'/vendor/lib/modules/focaltech_touch_ft8725.ko',
    'sha256':hashlib.sha256(r.stdout).hexdigest(),'bytes':len(r.stdout),'read_only_capture':True},indent=2)+'\n')
print('Saved read-only touch wiring and Android input configuration.')
