"""Read-only follow-up capture and source-linked facts; never writes phone partitions."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'xnu-kernel-mtk-helio/tools'))
from devicetree import parse, strings, from_dtb

capture = Path(sys.argv[1]).resolve()
serial = sys.argv[2]
adb = HERE.parent / '.tools/platform-tools/adb.exe'


def root(command):
    result = subprocess.run([str(adb), '-s', serial, 'exec-out', 'su', '-c', command],
                            capture_output=True, timeout=60, check=True)
    return result.stdout


assert root('id -u').strip() == b'0', 'No root access'
assert root('getprop ro.product.model').strip() == b'KINGKONG 9', 'Wrong target model'
commands = {
    'ramoops-parameters.txt': 'for f in /sys/module/ramoops/parameters/*; do echo "$f"; cat "$f"; done',
    'input-devices.txt': 'cat /proc/bus/input/devices',
    'display-runtime.txt': 'cat /sys/class/drm/card0-DSI-1/modes; cat /sys/class/drm/card0-DSI-1/status; ls -l /sys/bus/mipi-dsi/devices/*/driver',
    'root-verification.txt': 'id; magisk -v; getprop ro.boot.slot_suffix; getprop sys.boot_completed; getprop ro.boot.veritymode',
}
for name, command in commands.items():
    (capture / name).write_bytes(root(command))
prefix = root('dd if=/dev/block/by-name/super bs=4096 count=256 2>/dev/null')
assert len(prefix) == 1024 * 1024 and prefix[4096:4100] == struct.pack('<I', 0x616c4467)
(capture / 'super-prefix.bin').write_bytes(prefix)
blob = (capture / 'live.dtb').read_bytes()
nodes = dict(parse(blob))
assert nodes['/reserved-memory']['#address-cells'] == struct.pack('>I', 2)
assert nodes['/reserved-memory']['#size-cells'] == struct.pack('>I', 2)
assert nodes['/reserved-memory'].get('ranges', b'') == b''
reservations = []
for path, props in nodes.items():
    if not path.startswith('/reserved-memory/') or 'reg' not in props:
        continue
    reg = props['reg']
    assert len(reg) % 16 == 0
    reservations.append({'node': path, 'compatible': strings(props.get('compatible', b'')),
                         'ranges': [{'base': hex(base), 'bytes': size}
                                    for base, size in struct.iter_unpack('>QQ', reg)]})
iomem = (capture / 'iomem.txt').read_text()
special = []
for line in iomem.splitlines():
    match = re.match(r'\s*([0-9a-f]+)-([0-9a-f]+) : (.+)', line)
    if match and (match[3] in ('Kernel code', 'Kernel data', 'ramoops:console', 'ramoops:pmsg')):
        start, end = int(match[1], 16), int(match[2], 16)
        special.append({'label': match[3], 'base': hex(start), 'bytes': end - start + 1})
found = from_dtb(blob)
display_text = (capture / 'display-runtime.txt').read_text()
input_text = (capture / 'input-devices.txt').read_text()
panel_drivers = re.findall(r'/drivers/([^\s]+)', display_text)
input_names = re.findall(r'^N: Name="([^"]+)"', input_text, re.M)
report = {
    'source_capture': str(capture), 'facts_only_not_a_loader_configuration': True,
    'live_dtb_sha256': hashlib.sha256(blob).hexdigest(),
    'ram_reg_cells': [hex(v) for v in struct.unpack('>4I', nodes['/memory']['reg'])],
    'reserved_memory': reservations, 'iomem_regions': special,
    'imported_board_facts': found['board'], 'importer_missing': found['missing'],
    'display_modes': sorted(set(re.findall(r'^\d+x\d+$', display_text, re.M))),
    'bound_panel_drivers': panel_drivers,
    'input_device_names': input_names,
    'remaining': ['Framebuffer pitch/pixel layout and safe display handoff need validation.',
                  'XNU, chain stub, scratch and payload placement are not validated.',
                  'UFS/system delivery and device-specific drivers remain unfinished.',
                  'No iOS loader has been booted; slot B is still not a complete Android installation.'],
}
(capture / 'hardware-facts.json').write_text(json.dumps(report, indent=2) + '\n')
manifest = json.loads((capture / 'manifest.json').read_text())
manifest['capture_errors']['framebuffer.txt'] = 'No legacy fb0 interface; live DT and DRM facts captured separately.'
manifest['files'] = {p.name: {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
                     for p in capture.iterdir() if p.is_file() and p.name != 'manifest.json'}
(capture / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({'capture': str(capture), 'reserved_memory_nodes': len(reservations),
                  'iomem_regions': special, 'board_facts': found['board']}, indent=2))
