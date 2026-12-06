"""Read Android's GPU driver information without changing GPU power or clocks."""
import datetime, hashlib, json, subprocess
from pathlib import Path

P = Path(__file__).resolve().parent
ADB = P.parent / '.tools/platform-tools/adb.exe'
stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
out = P / 'gpu-bringup' / ('android-' + stamp)
out.mkdir(parents=True, exist_ok=False)
commands = {
    'identity': 'getprop ro.product.model; getprop ro.boot.slot_suffix; id',
    'gpuinfo': 'cat /sys/class/misc/mali0/device/gpuinfo',
    'gpu-path': 'readlink -f /sys/class/misc/mali0/device; ls /sys/class/misc/mali0/device',
    'gpufreq-paths': 'ls -d /proc/gpufreq*; ls /proc/gpufreq*',
    'gpufreq-status': 'cat /proc/gpufreqv2/gpufreq_status',
    'gpu-opp-table': 'cat /proc/gpufreqv2/gpu_working_opp_table',
    'modules': 'cat /proc/modules',
    'regulators': 'for r in /sys/class/regulator/regulator.*; do echo "$r"; cat "$r/name" "$r/state" "$r/microvolts" 2>/dev/null; done',
    'dt-gpu-paths': 'find /proc/device-tree -iname "*mali*" -o -iname "*mfg*" -o -iname "*gpu*"',
    'gpu-power-state': 'cat /sys/class/misc/mali0/device/power/runtime_status; cat /sys/class/misc/mali0/device/power_policy',
}
results = {}
for name, command in commands.items():
    r = subprocess.run([str(ADB), '-s', 'DEVICE_PRIVATE_VALUE', 'shell', 'su', '-c', "'" + command + "'"],
                       capture_output=True, timeout=25)
    data = r.stdout + b'\nSTDERR:\n' + r.stderr
    (out / (name + '.txt')).write_bytes(data)
    results[name] = {'exit_code': r.returncode, 'sha256': hashlib.sha256(data).hexdigest()}
assert b'Mali-G57' in (out / 'gpuinfo.txt').read_bytes(), 'Unexpected GPU; inspect captured data'
(out / 'manifest.json').write_text(json.dumps({'utc': stamp, 'scope': 'Read-only Android driver/sysfs capture; no raw MMIO and no power/clock writes', 'results': results}, indent=2) + '\n')
print(out)
print((out / 'gpuinfo.txt').read_text())
print((out / 'gpufreq-status.txt').read_text()[:2600])
