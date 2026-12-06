"""Read-only capture for the next connected-device session; never roots or flashes.

Usage: python capture_runtime.py --serial SERIAL [--backup-boot]
The phone must already authorize ADB and provide root through su. Binary output
goes directly to local files, without PowerShell text conversion.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import struct

HERE = Path(__file__).resolve().parent
ADB = HERE.parent / '.tools' / 'platform-tools' / 'adb.exe'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--backup-boot', action='store_true',
                        help='also read both 64 MiB boot partitions to this PC')
    args = parser.parse_args()
    prefix = [str(ADB), '-s', args.serial]

    def run(*command, timeout=45):
        result = subprocess.run(prefix + list(command), capture_output=True, timeout=timeout)
        if result.returncode:
            raise RuntimeError(result.stderr.decode(errors='replace').strip() or
                               f'ADB command failed: {command[0]}')
        return result.stdout

    def root(command, timeout=45):
        # exec-out transports argv; an extra shell-quoting layer changes su's command.
        return run('exec-out', 'su', '-c', command, timeout=timeout)

    if run('get-state').strip() != b'device':
        raise RuntimeError('Phone is not in authorized Android ADB mode')
    model = run('shell', 'getprop', 'ro.product.model').decode().strip()
    if model != 'KINGKONG 9':
        raise RuntimeError(f'Wrong device model: {model!r}')
    if root('id -u').strip() != b'0':
        raise RuntimeError('Root is required for the live device tree; nothing was changed')
    tree = root('cat /sys/firmware/fdt')
    if len(tree) < 40 or struct.unpack_from('>I', tree)[0] != 0xd00dfeed:
        raise RuntimeError('Live FDT has no valid header; capture stopped')
    size = struct.unpack_from('>I', tree, 4)[0]
    if not 40 <= size <= len(tree):
        raise RuntimeError('Live FDT is truncated')
    output = HERE / 'runtime-captures' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    output.mkdir(parents=True, exist_ok=False)
    (output / 'live.dtb').write_bytes(tree[:size])
    commands = {
        'iomem.txt': 'cat /proc/iomem',
        'cmdline.txt': 'cat /proc/cmdline',
        'dmesg.txt': 'dmesg',
        'memory.txt': 'cat /proc/meminfo',
        'framebuffer.txt': 'for f in /sys/class/graphics/fb0/name /sys/class/graphics/fb0/virtual_size /sys/class/graphics/fb0/stride /sys/class/graphics/fb0/bits_per_pixel; do echo "$f"; cat "$f"; done',
        'partition-links.txt': 'ls -l /dev/block/by-name',
        'boot-properties.txt': 'for p in ro.product.model ro.board.platform ro.build.display.id ro.boot.slot_suffix ro.boot.flash.locked ro.boot.verifiedbootstate; do echo "$p"; getprop "$p"; done',
    }
    errors = {}
    for name, command in commands.items():
        try:
            data = root(command)
            (output / name).write_bytes(data)
            # exec-out has no shell-v2 exit-status channel; retain explicit optional failures.
            if name == 'framebuffer.txt' and b'No such file or directory' in data:
                errors[name] = 'Legacy fb0 sysfs files unavailable; inspect DRM and the live DT instead.'
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            errors[name] = str(error)
    if args.backup_boot:
        for slot in ('a', 'b'):
            blob = root(f'cat /dev/block/by-name/boot_{slot}', timeout=180)
            if len(blob) != 64 * 1024 * 1024 or blob[:8] != b'ANDROID!':
                raise RuntimeError(f'Unexpected boot_{slot} size/header; no backup accepted')
            (output / f'boot_{slot}.img').write_bytes(blob)
    manifest = {
        'model': model,
        'read_only': True,
        'files': {p.name: {'bytes': p.stat().st_size,
                           'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
                  for p in output.iterdir() if p.is_file()},
        'capture_errors': errors,
        'bootability_proven': False,
    }
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(output)
    if errors:
        print('Some optional captures failed; see manifest.json.')


if __name__ == '__main__':
    main()
