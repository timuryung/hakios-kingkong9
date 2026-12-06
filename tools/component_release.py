#!/usr/bin/env python3
"""Maintainer-only packaging of port-owned binaries; no Apple system images.

The two helper trees are reconstructed locally; Apple launch jobs are omitted
from the kit and regenerated from the owner's Apple download. No device I/O.
"""
import argparse
import hashlib
import json
import re
import stat
import struct
import zipfile
from pathlib import Path

REFERENCE_KERNEL = '0c911b67b819ab18d5127063e60f9bc602b9532ef2e0a383d3bc09d4f78e670f'
SOURCE_NOTICE = b'Darwin Kernel Version 22.5.0; Timurara; APSL-2.0 source: https://github.com/timuryung/hakios-kingkong9'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def public_kernel(data):
    if sha(data) != REFERENCE_KERNEL:
        raise ValueError('Unqualified reference kernel')
    matches = list(re.finditer(rb'Darwin Kernel Version 22\.5\.0:[^\0]+', data))
    if len(matches) != 2:
        raise ValueError('Expected exactly two build-version metadata strings')
    result = bytearray(data)
    ranges = []
    for match in matches:
        if len(SOURCE_NOTICE) > len(match[0]):
            raise ValueError('Source notice does not fit the existing version field')
        result[match.start():match.end()] = SOURCE_NOTICE.ljust(len(match[0]), b' ')
        ranges.append([match.start(), match.end()])
    # The qualified kernel also records its builder in osversion metadata and
    # __FILE__ diagnostic strings. Change only verified, fixed-size text fields.
    owner = re.search(rb'; ([A-Za-z0-9_]+):xnu-', matches[0][0])[1]
    prefix = b'/home/' + owner
    replacement = b'/src/kingkong9_'
    if len(prefix) != len(replacement) or len(owner) < len(b'Timurara'):
        raise ValueError('Unexpected diagnostic path/owner field size')
    sections = {}; at = 32
    for _ in range(struct.unpack_from('<I', data, 16)[0]):
        command, size = struct.unpack_from('<II', data, at)
        if command == 0x19:
            for index in range(struct.unpack_from('<I', data, at + 64)[0]):
                section = at + 72 + 80 * index
                name = data[section:section + 16].split(b'\0')[0]
                segment = data[section + 16:section + 32].split(b'\0')[0]
                length = struct.unpack_from('<Q', data, section + 40)[0]
                offset = struct.unpack_from('<I', data, section + 48)[0]
                sections[segment, name] = (offset, offset + length)
        at += size
    start, end = sections[b'__TEXT', b'__cstring']
    for match in re.finditer(re.escape(prefix) + rb'(?=/xnu-)', data):
        if not start <= match.start() < match.end() <= end or data[match.start() - 1] != 0:
            raise ValueError('Diagnostic path outside the expected string section')
        result[match.start():match.end()] = replacement
        ranges.append([match.start(), match.end()])
    owner_fields = list(re.finditer(b'\0' + re.escape(owner) + b'\0', data))
    if len(owner_fields) != 1:
        raise ValueError('Unexpected kernel builder metadata')
    start, end = sections[b'__TEXT', b'__const']
    match = owner_fields[0]; first, last = match.start() + 1, match.end() - 1
    if not start <= first < last <= end:
        raise ValueError('Builder metadata outside the expected constant section')
    result[first:last] = b'Timurara'.ljust(len(owner), b' ')
    ranges.append([first, last])
    if owner.lower() in bytes(result).lower():
        raise ValueError('Private builder identity remains')
    proof = {'reference_sha256': REFERENCE_KERNEL, 'public_sha256': sha(result),
             'metadata_ranges': sorted(ranges),
             'all_bytes_outside_metadata_fields_unchanged': True,
             'fields': 'two version strings, builder name, diagnostic source-path prefixes',
             'byte_length_unchanged': len(result) == len(data), 'native_tested': False}
    return bytes(result), proof


def tree_manifest(root, blobs):
    result = {}
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root).as_posix()
        if any(x in name.split('/') for x in ('.ssh', '.git')) or name.startswith('fw/'):
            raise ValueError('Private/firmware input is not publishable: ' + name)
        mode = stat.S_IMODE(path.lstat().st_mode)
        if path.is_symlink():
            result[name] = {'type': 'symlink', 'target': str(path.readlink()), 'mode': mode}
        elif path.is_dir():
            result[name] = {'type': 'directory', 'mode': mode}
        elif path.is_file():
            data = path.read_bytes(); digest = sha(data)
            record = {'type': 'file', 'mode': mode, 'bytes': len(data), 'sha256': digest}
            if name.startswith('LaunchDaemons/com.apple.') and name.endswith('.plist'):
                record['generate'] = 'apple-launch-job'
            else:
                # Paths and identities must not leak through compiled debug data.
                if re.search(rb'(?:/home/[^/\s\0]+/|[A-Za-z]:[\\/]Users[\\/])', data):
                    raise ValueError('Private build path found in ' + name)
                blobs[digest] = data
            result[name] = record
        else:
            raise ValueError('Unsupported tree entry: ' + name)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('kernel', 'base-tree', 'controls-tree', 'stage0', 'mesa-source', 'out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--source-url', required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError('Never overwrite a published component kit')
    root = Path(__file__).resolve().parents[1]
    kernel, proof = public_kernel(args.kernel.read_bytes())
    blobs = {sha(kernel): kernel}
    stage0 = args.stage0.read_bytes(); blobs[sha(stage0)] = stage0
    manifest = {'schema': 1, 'source_url': args.source_url, 'kernel': {'sha256': sha(kernel), 'bytes': len(kernel)},
                'kernel_metadata_change': proof, 'stage0': {'sha256': sha(stage0), 'bytes': len(stage0)},
                'trees': {name: tree_manifest(path, blobs) for name, path in
                          (('base', args.base_tree), ('controls', args.controls_tree))},
                'contains_apple_system_binaries': False, 'contains_vendor_firmware': False}
    files = {'manifest.json': (json.dumps(manifest, sort_keys=True, indent=2) + '\n').encode()}
    files.update({'blobs/' + digest: data for digest, data in blobs.items()})
    for name, path in [('APSL-2.0.txt', root / 'xnu-kernel-mtk-helio/LICENSES/APSL-2.0.txt'),
                       ('MIT.txt', root / 'xnu-kernel-mtk-helio/LICENSES/MIT.txt'),
                       ('Mesa.txt', args.mesa_source / 'docs/license.rst'),
                       ('libdeflate.txt', root / 'xnu-kernel-mtk-helio/kernel/overlay/bsd/miscfs/apfs/libdeflate/COPYING')]:
        files['LICENSES/' + name] = path.read_bytes()
    # Retain every Mesa license and its distributed copyright notices, including
    # file-specific holders, rather than treating the overview as a license.
    notices = []
    for path in sorted(args.mesa_source.rglob('*')):
        if not path.is_file() or '.git' in path.parts:
            continue
        if path.parent == args.mesa_source / 'licenses':
            files['LICENSES/Mesa-' + path.name] = path.read_bytes()
        if path.suffix in ('.c', '.h', '.cpp', '.hpp', '.py', '.rs', '.txt', '.rst'):
            try:
                lines = path.read_text(encoding='utf-8').splitlines()
            except UnicodeError:
                continue
            selected = set()
            for index, line in enumerate(lines):
                if 'copyright' in line.lower():
                    selected.update(range(max(0, index - 2), min(len(lines), index + 7)))
            if selected:
                notices.append(str(path.relative_to(args.mesa_source)) + '\n' + '\n'.join(lines[i] for i in sorted(selected)))
    files['LICENSES/Mesa-copyright-notices.txt'] = ('\n\n'.join(notices) + '\n').encode()
    files['NOTICE.txt'] = ('Experimental port binaries by Timurara. No Apple system images, SDK or vendor firmware.\n'
        'XNU and modifications: APSL 2.0; source and port modifications: ' + args.source_url + '\n'
        'Apple XNU base: https://github.com/apple-oss-distributions/xnu/tree/xnu-8796.121.2\n'
        'Mesa 25.0.7 source: https://archive.mesa3d.org/mesa-25.0.7.tar.xz\n'
        'Mesa modifications: tools/mesa and kingkong9-assessment/gpu-bringup in the source tree.\n'
        'Other notices and file-specific licenses remain in that source tree.\n'
        'Fixed-size version, builder and diagnostic source-path strings were replaced to remove private build identity.\n'
        'This kit is a developer preview, not fresh-device hardware qualification.\n').encode()
    with zipfile.ZipFile(args.out, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name); entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16; archive.writestr(entry, data)
    result = {'kit_sha256': sha(args.out.read_bytes()), 'kit_bytes': args.out.stat().st_size,
              'kernel': manifest['kernel'], 'kernel_metadata_change': proof, 'blob_count': len(blobs)}
    args.out.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'kernel_metadata_change'}, indent=2))


if __name__ == '__main__':
    main()
