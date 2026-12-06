"""Observe Android input events and the FT8725 driver's cached packet only."""
import argparse,concurrent.futures,datetime,json,subprocess
from pathlib import Path
P=Path(__file__).resolve().parent;ADB=P.parent/'.tools/platform-tools/adb.exe'
ap=argparse.ArgumentParser();ap.add_argument('--seconds',type=int,default=120);args=ap.parse_args()
assert 30<=args.seconds<=180
out=P/'touch-bringup'/('input-session-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
out.mkdir()
commands={f'event{i}':f'timeout {args.seconds} getevent -lt /dev/input/event{i}' for i in range(3)}
commands['cached-packets']=f"timeout {args.seconds} sh -c 'while true; do cat /proc/uptime; cat /sys/bus/i2c/devices/0-0038/fts_touch_point; sleep 0.1; done'"
def capture(item):
    name,cmd=item
    with (out/(name+'.txt')).open('wb') as stdout,(out/(name+'.stderr.txt')).open('wb') as stderr:
        r=subprocess.run([str(ADB),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',cmd],stdout=stdout,stderr=stderr,timeout=args.seconds+20)
    return name,r.returncode
print('Capturing for',args.seconds,'seconds:',out,flush=True)
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    results=dict(pool.map(capture,commands.items()))
(out/'capture.json').write_text(json.dumps({'seconds':args.seconds,'exit_codes':results,'read_only':True,'scope':'event0 PMIC, event1 keypad, event2 touch, cached FT packet; no I2C commands'},indent=2)+'\n')
print(json.dumps(results),flush=True)
