"""Export built components and hashes. This does not construct or flash a boot image."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-root', type=Path, required=True)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sources = {'xnu-arm64.experimental.macho': args.kernel,
               'root.apfs': args.build_root / 'userland/root.apfs',
               'system.apfs': args.build_root / 'userland/system.apfs'}
    for name, path in sources.items():
        with path.open('rb') as stream:
            header = stream.read(64)
        if name.endswith('.macho'):
            if len(header) < 32 or struct.unpack_from('<II', header) != (0xfeedfacf, 0x100000c):
                raise ValueError('Kernel is not an ARM64 Mach-O executable')
        elif len(header) < 40 or header[32:36] != b'NXSB':
            raise ValueError(f'{name} is not an APFS container')
    args.output.mkdir(parents=True, exist_ok=True)
    total = sum(p.stat().st_size for p in sources.values())
    if shutil.disk_usage(args.output).free < total + 1024 ** 3:
        raise RuntimeError('Insufficient free space for component export')
    records = {}
    for name, source in sources.items():
        destination = args.output / name
        temporary = destination.with_suffix(destination.suffix + '.partial')
        shutil.copyfile(source, temporary)
        source_hash = digest(source)
        if digest(temporary) != source_hash:
            raise RuntimeError(f'{name}: copied checksum mismatch')
        temporary.replace(destination)
        records[name] = {'bytes': destination.stat().st_size, 'sha256': source_hash,
                         'source': str(source)}
        print(f'Exported and verified {name}', flush=True)
    logs = args.output / 'logs'
    logs.mkdir(exist_ok=True)
    for name in ('kernel-build.log', 'kernel-package.log', 'system-fetch.log',
                 'userland-build.log', 'root-image-check.log', 'device-tree-tests.log',
                 'check.log', 'final-host-checks.log'):
        source = args.build_root / 'build/logs' / name
        if source.is_file():
            shutil.copyfile(source, logs / name)
    manifest = {
        'device_target': 'CUBOT KINGKONG 9 / MT6789',
        'status': 'Experimental offline components; phone-specific loader incomplete',
        'flashable_boot_image': False,
        'device_boot_tested': False,
        'files': records,
        'limitations': [
            'The kernel uses upstream build configuration BCM2837; no complete MT6789 board package was enabled.',
            'No validated live DRAM, framebuffer, ramoops or loader stack/relocation configuration.',
            'No validated system-image delivery method under the boot_a-only write constraint.',
            'Phone-specific firmware and GPU/Wi-Fi/audio/camera support are not supplied.',
            'Optional helper entitlement signing was unavailable (ldid absent); see build log.',
            'Files must not be flashed directly to an Android boot partition.',
        ],
    }
    (args.output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    (args.output / 'READ-ME.txt').write_text(
        'EXPERIMENTAL COMPONENTS - NOT A FLASHABLE PHONE IMAGE\n\n'
        'xnu-arm64.experimental.macho: compiled ARM64 kernel component.\n'
        'root.apfs: small HakiOS helper filesystem.\n'
        'system.apfs: iOS 16.5 / 20F66 filesystem prepared by the upstream recipe.\n\n'
        'These files have not booted on the KINGKONG 9. The device loader and drivers\n'
        'remain incomplete. See manifest.json, logs/, and ../build-inputs.json.\n'
        'No flashing is performed by this exporter. Do not flash these files directly.\n')


if __name__ == '__main__':
    main()
