#!/usr/bin/env python3
"""Staged KingKong 9 V33 installer PREVIEW; no automatic unlock/root or downloads.

Plan and inspect are host-only. Mutating commands require --apply-plan SHA256.
The user's own exact system inputs and a device-specific validated boot build
are required. No fresh-device hardware qualification is claimed.
"""
import argparse
import contextlib
import gzip
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from fresh_phone import Device, FIRMWARE, backup_guard, inventory, new_output, verify_backup
from kk9_lp import ALIGN, MAXIMUM, PREFIX, SUPER_BYTES, allocation, compatible, copies, fallback, need, sha, transact

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'xnu-kernel-mtk-helio/loader'))
from bootimg_v4 import parse as boot_parse
sys.path.insert(0, str(ROOT / 'xnu-kernel-mtk-helio/tools'))
from devicetree import parse as fdt_parse
from dt_identity import runtime_hash
from helper_profiles import qualified as helper_profile, verify as verify_helper

INPUTS = {
    'root.apfs': (4194304, '1d44850f1b99d99bbbd8ab901a3317f1af8ddff619bf6804c75803b3ba44641c'),
    'system.apfs': (2476732416, '023449a0d56c72a9641ee72639e47950475f4e5071bed3fc4bdae9f3cbcf38c4'),
}
# Official V33 image prefixes. Full captured partition hashes are also checked.
STOCK_B = {
    'boot_b': (67108864, 'a0ec206b071258e35348ccd044de4a45dedb1c596aaf5807b5adfb2243ee2e2f'),
    'vendor_boot_b': (67108864, '159b77ab3bea4f2b2a61d98b55c8192a7f571c98fcdb7dc385c5e84d944f50ec'),
    'dtbo_b': (8388608, 'dc32febc8a95dcb417936b1afa12feba2941785c0b7f4cdda068b2c94904e749'),
    'vbmeta_b': (8192, 'baf6bac18c719aa4b8e1def9ed2e5d84316546b792a5a765da4a656c1c9ce60d'),
    'vbmeta_system_b': (4096, '07622cc444dfa69c81876e09f62e3fc667d4894b8ec1d033d80b81bed0059387'),
    'vbmeta_vendor_b': (4096, '40a7c0693a963088c3f97d22a20df32f3b384e835ea990be589f4656e8a86269'),
}


def digest_file(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verify_bundle(path, expected):
    need(path.stat().st_size == expected['bytes'], 'Truncated system bundle')
    with path.open('rb') as stream:
        header = stream.read(ALIGN)
        need(header[:8] == b'HKUFS001' and struct.unpack_from('<I', header, 8)[0] == 1, 'Invalid system bundle format')
        length = struct.unpack_from('<I', header, 12)[0]
        need(0 < length <= ALIGN - 4096, 'Invalid bundle manifest length')
        raw = header[4096:4096 + length]
        need(hashlib.sha256(raw).digest() == header[16:48] and json.loads(raw) == expected, 'Bundle manifest changed')
        need(not any(header[48:4096]) and not any(header[4096 + length:]), 'Nonzero bundle header padding')
        need([s['name'] for s in expected['segments']] == list(INPUTS), 'Unsupported bundle segments')
        for segment in expected['segments']:
            need((segment['bytes'], segment['sha256']) == INPUTS[segment['name']] and stream.tell() == segment['offset'], 'Unexpected segment input/offset')
            remaining = segment['bytes']; digest = hashlib.sha256()
            while remaining:
                data = stream.read(min(remaining, 1 << 20))
                need(bool(data), 'Truncated APFS segment'); digest.update(data); remaining -= len(data)
            need(digest.hexdigest() == segment['sha256'], 'Bundle segment checksum failed')
        need(not any(stream.read()), 'Nonzero bundle tail padding')


def durable(path, value):
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, indent=2); stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    temporary.replace(path)


@contextlib.contextmanager
def lock(folder):
    with (folder / 'installer.lock').open('a+b') as stream:
        stream.seek(0, 2)
        if stream.tell() == 0:
            stream.write(b'0'); stream.flush()
        stream.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def gpt_partitions(backup):
    header = (backup / 'gpt-primary-header.bin').read_bytes()
    data = (backup / 'gpt-primary-entries.bin').read_bytes()
    count, width = struct.unpack_from('<II', header, 80)
    need(128 <= width <= 4096 and count * width <= len(data), 'Invalid captured GPT entries')
    result = {}
    for i in range(count):
        entry = data[i * width:(i + 1) * width]
        if entry[:16] == bytes(16):
            continue
        label = entry[56:128].decode('utf-16-le').rstrip('\0')
        need(label not in result, 'Duplicate GPT partition')
        first, last = struct.unpack_from('<QQ', entry, 32)
        result[label] = (first, last)
    for name, size in (('super', SUPER_BYTES), ('boot_a', 64 << 20), ('boot_b', 64 << 20)):
        need(name in result and (result[name][1] - result[name][0] + 1) * 4096 == size,
             'Unexpected GPT partition size: ' + name)
    return result


def prepare(args):
    backup = args.backup.resolve()
    verify_backup(backup)
    info = read_json(backup / 'inventory.json')
    need(all(info['checks'].values()) and info['properties']['ro.boot.slot_suffix'] == '_a', 'Capture rooted normal Android A on exact V33')
    need(info['properties']['ro.boot.flash.locked'] == '0', 'Bootloader must be unlocked')
    before = (backup / 'super-prefix.bin').read_bytes()
    need(len(before) == ALIGN and before[:PREFIX] == (backup / 'super-metadata.bin').read_bytes(), 'Capture full super prefix with updated backup tool')
    partitions = gpt_partitions(backup)
    manifest = read_json(backup / 'backup-manifest.json')
    need((backup / 'gpt-prefix.bin').read_bytes()[4096:8192] == (backup / 'gpt-primary-header.bin').read_bytes(), 'GPT capture inconsistency')
    for label, (size, expected) in STOCK_B.items():
        with (backup / (label + '.img')).open('rb') as stream:
            need(sha(stream.read(size)) == expected, 'B does not contain matching stock V33 ' + label)
    paths = {'root.apfs': args.root_apfs.resolve(), 'system.apfs': args.system_apfs.resolve()}
    for label, path in paths.items():
        size, expected = INPUTS[label]
        need(path.stat().st_size == size and digest_file(path) == expected,
             'Only the identified reference system inputs are supported: ' + label)
    repaired, repair_needed = fallback(before)
    size = (ALIGN + sum(x[0] for x in INPUTS.values()) + ALIGN - 1) // ALIGN * ALIGN
    installed, offset = allocation(repaired, size)
    out = new_output(args.out)
    need(shutil.disk_usage(out).free >= size + (256 << 20), 'Insufficient host space')
    for label, data in (('factory-prefix.bin', before), ('fallback-prefix.bin', repaired), ('installed-prefix.bin', installed)):
        (out / label).write_bytes(data)
    segments = []; cursor = ALIGN
    for label, (length, expected) in INPUTS.items():
        segments.append({'name': label, 'offset': cursor, 'bytes': length, 'sha256': expected}); cursor += length
    bundle_manifest = {'format': 1, 'target': 'CUBOT KINGKONG 9 / MT6789', 'host_only': True,
                       'ufs_lun': 2, 'block_bytes': 4096, 'bytes': size,
                       'proposed_first_lba': partitions['super'][0] + offset // 4096,
                       'required_metadata_sha256': sha(installed),
                       'gpt_prefix_sha256': digest_file(backup / 'gpt-prefix.bin'), 'segments': segments}
    raw = json.dumps(bundle_manifest, sort_keys=True, separators=(',', ':')).encode()
    header = b'HKUFS001' + struct.pack('<II', 1, len(raw)) + hashlib.sha256(raw).digest()
    header += bytes(4096 - len(header)) + raw + bytes(ALIGN - 4096 - len(raw))
    bundle = out / 'darwin-system.bundle'
    with bundle.open('xb') as target:
        target.write(header)
        for path in paths.values():
            with path.open('rb') as source:
                shutil.copyfileobj(source, target, 1 << 20)
        target.write(bytes(size - target.tell())); target.flush(); os.fsync(target.fileno())
    verify_bundle(bundle, bundle_manifest)
    shutil.copyfile(backup / 'boot_a.img', out / 'android-a.img')
    plan = {'format': 1, 'firmware': FIRMWARE, 'serial': info['serial'], 'backup': str(backup),
            'offline_fixture': bool(info.get('offline_fixture', False)),
            'backup_manifest_sha256': digest_file(backup / 'backup-manifest.json'),
            'fallback_repair_needed': repair_needed, 'super_bytes': SUPER_BYTES,
            'bundle_offset': offset, 'bundle_bytes': size, 'bundle_sha256': digest_file(bundle),
            'bundle_manifest': bundle_manifest, 'gpt_partitions': partitions,
            'boot_a_sha256': manifest['files']['boot_a.img']['sha256'],
            'b_partitions': {n: manifest['files'][n + '.img'] for n in STOCK_B},
            'prefixes': {n: sha(b) for n, b in [('factory', before), ('fallback', repaired), ('installed', installed)]},
            'fresh_device_tested': False, 'independent_android_b_system_backup': False,
            'writes': ['bounded new bundle range in unused super space', 'bounded LP metadata copies', 'boot_a only when a validated build is attached']}
    durable(out / 'plan.json', plan)
    print('Prepared private plan:', out)
    print('Plan SHA-256:', digest_file(out / 'plan.json'))
    print('No phone commands issued. A matching validated boot build is still required.')


class Installer:
    def __init__(self, folder, device=None, fastboot='fastboot', boot_serial=None):
        self.folder = folder.resolve(); self.plan = read_json(self.folder / 'plan.json')
        self.token = digest_file(self.folder / 'plan.json'); self.device = device
        self.fastboot, self.boot_serial = fastboot, boot_serial
        p = self.plan
        need(p['format'] == 1 and p['firmware'] == FIRMWARE and p['super_bytes'] == SUPER_BYTES, 'Unsupported plan')
        self.backup = Path(p['backup']); verify_backup(self.backup)
        need(digest_file(self.backup / 'backup-manifest.json') == p['backup_manifest_sha256'], 'Backup manifest changed')
        backup_manifest = read_json(self.backup / 'backup-manifest.json')
        captured = read_json(self.backup / 'inventory.json')
        need(p['serial'] == captured['serial'] and p['boot_a_sha256'] == backup_manifest['files']['boot_a.img']['sha256'],
             'Plan identity/Android recovery image differs from backup')
        need(set(p['b_partitions']) == set(STOCK_B) and all(p['b_partitions'][k] == backup_manifest['files'][k + '.img'] for k in STOCK_B),
             'Plan omitted or changed a stock B recovery check')
        need(p['gpt_partitions'] == {k: list(v) for k, v in gpt_partitions(self.backup).items()}, 'Plan GPT differs from backup')
        self.prefixes = {k: (self.folder / (k + '-prefix.bin')).read_bytes() for k in ('factory', 'fallback', 'installed')}
        for key, data in self.prefixes.items():
            need(len(data) == ALIGN and sha(data) == p['prefixes'][key], 'Plan metadata checksum mismatch')
            copies(data)
        need(self.prefixes['factory'] == (self.backup / 'super-prefix.bin').read_bytes(), 'Factory metadata is not this backup')
        repaired, needed = fallback(self.prefixes['factory'])
        need(repaired == self.prefixes['fallback'] and needed == p['fallback_repair_needed'], 'Fallback plan is not reproducible')
        after, start = allocation(repaired, p['bundle_bytes'])
        need(after == self.prefixes['installed'] and start == p['bundle_offset'], 'Storage plan is not reproducible')
        m = p['bundle_manifest']
        need(m['required_metadata_sha256'] == p['prefixes']['installed'] and m['bytes'] == p['bundle_bytes'] and
             m['proposed_first_lba'] == p['gpt_partitions']['super'][0] + start // 4096 and
             m['gpt_prefix_sha256'] == digest_file(self.backup / 'gpt-prefix.bin'), 'Bundle target metadata differs from plan')
        need(digest_file(self.folder / 'android-a.img') == p['boot_a_sha256'], 'Android recovery image changed')
        self.journal_path = self.folder / 'journal.json'
        self.journal = read_json(self.journal_path) if self.journal_path.exists() else {'plan_sha256': self.token, 'phase': 'planned'}
        need(self.journal['plan_sha256'] == self.token, 'Journal belongs to another plan')

    def save(self, **changes):
        self.journal.update(changes); durable(self.journal_path, self.journal)

    def read_prefix(self):
        return self.device.read('/dev/block/by-name/super', 0, ALIGN)

    def health(self, target=None):
        need(not self.plan.get('offline_fixture'), 'Offline replay fixtures cannot access a phone')
        need(self.device is not None and self.device.serial == self.plan['serial'], 'Wrong device serial')
        info = inventory(self.device); backup_guard(self.device, info)
        need(info['properties']['ro.boot.slot_suffix'] == '_a', 'Return to rooted normal Android A first')
        need(self.device.shell('getprop ro.boot.veritymode').strip() == b'enforcing', 'Unexpected Android verity state')
        need(int(self.device.shell('blockdev --getsize64 /dev/block/by-name/super', root=True)) == SUPER_BYTES, 'Super size changed')
        for label, expected in [('boot_a', self.plan['boot_a_sha256'])] + [(k, v['sha256']) for k, v in self.plan['b_partitions'].items()]:
            actual = self.device.shell('sha256sum /dev/block/by-name/' + label, root=True, timeout=300).decode().split()[0]
            need(actual == expected, 'Android partition changed: ' + label)
        gpt = read_json(self.backup / 'backup-manifest.json')['files']['gpt-prefix.bin']
        need(self.device.read(gpt['source'], 0, 32768) == (self.backup / 'gpt-prefix.bin').read_bytes(), 'GPT changed')
        need(runtime_hash(self.device.shell('cat /sys/firmware/fdt', root=True), fdt_parse) ==
             runtime_hash((self.backup / 'hardware.dtb').read_bytes(), fdt_parse),
             'Live DT configuration changed; recapture and replan')
        if target is not None:
            need(self.read_prefix() == self.prefixes[target], 'Live shared metadata is not the planned ' + target + ' state')

    def stage(self, file, suffix):
        need(re.fullmatch(r'[a-z-]+', suffix), 'Invalid stage name')
        remote = '/data/local/tmp/hakios-installer-' + self.token[:16] + '-' + suffix
        self.device.run('push', str(file), remote, timeout=1800)
        value = self.device.shell('sha256sum ' + remote, root=True, timeout=1200).decode().split()[0]
        need(value == digest_file(file), 'Staged file checksum mismatch')
        return remote

    def liblp(self, target):
        """Android's independent parser must accept all maps and reject corruption."""
        for index in range(4):
            raw = self.prefixes[target][12288 + min(index, 2) * MAXIMUM:12288 + (min(index, 2) + 1) * MAXIMUM]
            data = bytearray(self.prefixes[target][4096:8192] + raw)
            if index == 3:
                data[4096 + 48] ^= 1
            local = self.folder / ('liblp-' + str(index) + '.img'); local.write_bytes(data)
            remote = self.stage(local, 'liblp-' + ('a', 'b', 'c', 'bad')[index])
            dest = '/metadata/hakios-installer-' + self.token[:16] + '-' + str(index) + '.img'
            try:
                self.device.shell(f'cp {remote} {dest} && chmod 644 {dest} && chcon u:object_r:system_file:s0 {dest}', root=True)
                need(self.device.shell('sha256sum ' + dest, root=True).decode().split()[0] == sha(data), 'liblp temp-file hash mismatch')
                # Invalid input should return nonzero; inspect the explicit marker
                # without making a nonzero exit disappear from other operations.
                output = self.device.shell(f'lpdump {dest} 2>&1; printf "\\nLP_EXIT=%s\\n" "$?"', root=True)
                (self.folder / ('liblp-' + str(index) + '.txt')).write_bytes(output)
                if index < 3:
                    need(b'LP_EXIT=0' in output and b'Metadata version: 10.2' in output and b'Failed' not in output, 'Android liblp rejected candidate')
                else:
                    need(b'LP_EXIT=0' not in output and b'Failed to read metadata' in output, 'liblp negative control did not fail as expected')
            finally:
                self.device.shell(f'rm -f {dest} {remote}', root=True)

    def metadata(self, before, after, rollback=False):
        start, end = self.prefixes[before], self.prefixes[after]
        selected = before if rollback else after
        remote = self.stage(self.folder / (selected + '-prefix.bin'), 'metadata')
        pending = self.journal.get('pending_copy') if rollback else None
        self.health()
        def write(offset, data):
            need(offset in [12288 + i * MAXIMUM for i in range(6)] and len(data) == MAXIMUM, 'Unbounded metadata write')
            need(data == self.prefixes[selected][offset:offset + MAXIMUM], 'Unplanned metadata bytes')
            backup_guard(self.device, inventory(self.device))
            block = offset // 4096
            self.device.shell(f'dd if={remote} of=/dev/block/by-name/super bs=4096 skip={block} seek={block} count=16 conv=notrunc,fsync', root=True)
        transact(self.read_prefix, write, lambda d: self.save(**d), start, end, pending=pending, rollback=rollback)

    def repair_fallback(self):
        need(self.journal['phase'] == 'planned', 'Unfinished or completed operation; inspect state')
        need(self.journal.get('recovery_verified'), 'Run verify-recovery from physical Fastboot first')
        self.health('factory'); self.liblp('fallback'); self.health('factory')
        self.save(operation='fallback', before='factory', after='fallback', pending_copy=None, phase='fallback-started')
        self.metadata('factory', 'fallback')
        self.health('fallback'); self.save(phase='fallback-awaiting-boot-tests')

    def fb(self, *args):
        need(not self.plan.get('offline_fixture'), 'Offline replay fixtures cannot access Fastboot')
        need(self.boot_serial == self.plan['serial'], 'Fastboot identity differs from this device plan')
        need(self.boot_serial and re.fullmatch(r'[A-Za-z0-9_.:-]+', self.boot_serial) and not self.boot_serial.startswith('-'), 'Supply the actual Fastboot serial')
        result = subprocess.run([self.fastboot, '-s', self.boot_serial, *args], capture_output=True, timeout=90)
        with (self.folder / 'fastboot-transcript.txt').open('ab') as stream:
            stream.write(('fastboot ' + ' '.join(args[:2]) + '\n').encode() + result.stdout + result.stderr)
        need(result.returncode == 0, 'Fastboot failed; use hardware menu and recover Android A')
        return result.stdout + result.stderr

    def select(self, slot, from_android=True):
        need(slot in ('a', 'b'), 'Invalid slot')
        if from_android:
            self.device.run('reboot', 'bootloader')
        need(b'k6789v1_64' in self.fb('getvar', 'product'), 'Unexpected Fastboot product')
        self.fb('set_active', slot); self.fb('reboot')

    def wait(self, slot, seconds=240):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                values = [self.device.shell('getprop ' + prop, timeout=10).decode().strip() for prop in
                          ('ro.boot.slot_suffix', 'sys.boot_completed', 'ro.build.display.id', 'ro.boot.veritymode')]
                if values == ['_' + slot, '1', FIRMWARE, 'enforcing']:
                    return values
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            time.sleep(3)
        raise ValueError('Android did not return. Enter hardware Fastboot and use recover-a; do not start a new operation.')

    def test_android(self):
        need(self.journal['phase'] in ('fallback-awaiting-boot-tests', 'storage-awaiting-boot-tests'), 'Not awaiting a boot test')
        target = 'fallback' if self.journal['phase'].startswith('fallback') else 'installed'
        self.health(target)
        self.save(phase='testing-b', test_target=target)
        self.select('b'); b = self.wait('b')
        self.save(android_b_observed=b, phase='returning-a')
        self.select('a'); a = self.wait('a'); self.health(target)
        self.save(phase='fallback-verified' if target == 'fallback' else 'installed-verified',
                  boot_test={'prefix_sha256': self.plan['prefixes'][target], 'boot_a_sha256': self.plan['boot_a_sha256'],
                             'boot_b_sha256': self.plan['b_partitions']['boot_b']['sha256'], 'a': a, 'b': b})

    def install_storage(self):
        need(self.journal['phase'] == 'fallback-verified' and
             self.journal['boot_test']['prefix_sha256'] == self.plan['prefixes']['fallback'], 'Prove Android B then A before installing storage')
        candidate = self.folder / 'candidate'
        attached = read_json(candidate / 'attachment.json')
        build = self.validate_build(candidate)
        need(attached['plan_sha256'] == self.token and attached['image_sha256'] == build['image_sha256'],
             'Attach a matching validated boot build before changing shared storage')
        bundle = self.folder / 'darwin-system.bundle'
        need(bundle.stat().st_size == self.plan['bundle_bytes'] and digest_file(bundle) == self.plan['bundle_sha256'], 'Bundle changed')
        verify_bundle(bundle, self.plan['bundle_manifest'])
        self.health('fallback'); self.liblp('installed'); self.health('fallback')
        need(self.device.shell('set -o pipefail; false | true; echo $?', root=True).strip() == b'1', 'Device shell lacks pipeline failure propagation')
        available = int(self.device.shell('df -k /data/local/tmp', root=True).decode().splitlines()[-1].split()[-3]) * 1024
        need(available > self.plan['bundle_bytes'] + (256 << 20), 'Insufficient phone staging space')
        remote = self.stage(bundle, 'bundle')
        self.health('fallback')
        offset, count = self.plan['bundle_offset'] // 4096, self.plan['bundle_bytes'] // 4096
        self.save(operation='storage', before='fallback', after='installed', pending_copy=None, phase='bundle-write')
        self.device.shell(f'dd if={remote} of=/dev/block/by-name/super bs=4096 seek={offset} count={count} conv=notrunc,fsync', root=True, timeout=1800)
        actual = self.device.shell(f'set -o pipefail; dd if=/dev/block/by-name/super bs=4096 skip={offset} count={count} 2>/dev/null | sha256sum', root=True, timeout=1800).decode().split()[0]
        need(actual == self.plan['bundle_sha256'], 'Bundle readback failed; metadata was not published')
        self.health('fallback'); self.save(phase='bundle-verified', bundle_readback_sha256=actual)
        self.metadata('fallback', 'installed'); self.health('installed')
        self.save(phase='storage-awaiting-boot-tests')
        self.device.shell('rm -f ' + remote, root=True)

    def rollback(self):
        need(self.journal.get('operation') in ('fallback', 'storage'), 'No journaled storage operation to roll back')
        need(self.journal['phase'] not in ('ios-running', 'restoring-a'), 'Restore normal A before metadata rollback')
        before, after = self.journal['before'], self.journal['after']
        need((before, after) in (('factory', 'fallback'), ('fallback', 'installed')), 'Unexpected journal transition')
        need(not (before == 'factory' and self.journal['phase'] == 'fallback-verified'),
             'Do not remove a verified Android B fallback; storage rollback preserves it')
        self.health()
        compatible(self.read_prefix(), self.prefixes[before], self.prefixes[after], self.journal.get('pending_copy'))
        self.metadata(before, after, rollback=True); self.health(before)
        self.save(phase='planned' if before == 'factory' else 'fallback-awaiting-boot-tests', operation=None)
        self.device.shell('rm -f /data/local/tmp/hakios-installer-' + self.token[:16] + '-bundle', root=True)

    def verify_recovery(self):
        need(self.journal['phase'] == 'planned', 'Verify hardware recovery before the first write')
        need(b'k6789v1_64' in self.fb('getvar', 'product'), 'Unexpected Fastboot product')
        # The user enters Fastboot with the buttons; this command never sends
        # adb reboot bootloader before checking that connection.
        self.fb('reboot'); self.wait('a'); self.health('factory')
        self.save(recovery_verified=True, recovery_scope='User-entered Fastboot connected; normal rooted A returned')

    def validate_build(self, directory):
        build = read_json(directory / 'build-verification.json')
        identity = read_json(directory / 'identity-provenance.json')
        need(identity['device_serial'] == self.plan['serial'], 'Boot build was prepared for another device identity')
        image = directory / 'boot-a-checkpoint.img'
        need(image.stat().st_size == 64 << 20 and digest_file(image) == build['image_sha256'], 'Boot image hash/size mismatch')
        need(build['checkpoint'] == 54 and build['ufs_system_root'] and build['full_partition_image_with_consistent_unsigned_avb'], 'Unsupported boot build')
        need(build['memory_ranges_checked'] and build['android_kernel_preserved'] and build['ramdisk_preserved'], 'Build lacks memory/Android return validation')
        need(build['required_super_sha256'] == self.plan['prefixes']['installed'], 'Build targets a different shared storage layout')
        need(build['xnu_sha256'] in ('0c911b67b819ab18d5127063e60f9bc602b9532ef2e0a383d3bc09d4f78e670f',
                                   '913adc048c10b6ad64796fcb6cd60e1c8a957ad662ac6f810fbcca1a8767bde3'), 'Unqualified XNU kernel')
        need(build['timed_runtime_seconds'] in (180, 300, 900) and build['gpu_render_requested'] and
             build['native_buttons_mode'] == 2 and build['native_ft_touch'], 'Unsupported runtime or input/GPU configuration')
        need(not any(value for key, value in build.items() if key.startswith('wifi_')), 'Wi-Fi experiments are not installable releases')
        for filename, minimum in (('emulator-tests.json', 9), ('full-system-boundary-tests.json', 5), ('ufs-tests.json', 58)):
            suite = read_json(directory / filename)
            need(suite['image_sha256'] == build['image_sha256'] and len(suite['tests']) >= minimum and
                 all(case['passed'] for case in suite['tests']), 'Missing/failing image-specific suite: ' + filename)
            need(len({t['case'] for t in suite['tests']}) == len(suite['tests']), 'Duplicate test cases do not count as coverage')
            if filename == 'emulator-tests.json':
                expected = {'real-xnu-el1-return', 'corrupt-apfs-load-declines-xnu', 'failed-hs-change-declines-xnu',
                            'corrupt-system-load-declines-xnu', 'el2-declines-xnu', 'corrupt-return-slot-declines-xnu',
                            'zero-timer-declines-xnu', 'unavailable-gic-declines-xnu', 'changed-display-declines-drawing'}
                need(expected <= {t['case'] for t in suite['tests']} and all(t['timer_state_restored'] and
                     t['gpu_power_configuration_restored'] and t['gpu_dma_stopped_before_android'] and
                     not t['ufs_storage_writes_permitted'] for t in suite['tests']), 'Incomplete return/cleanup coverage')
            if filename == 'ufs-tests.json':
                need(suite['ufs_driver_source_sha256'] == build['ufs_driver_source_sha256'] and
                     all(t['storage_write_commands'] == 0 for t in suite['tests']), 'UFS source/write-policy proof mismatch')
        cfg = build['config']; gpt = (self.backup / 'gpt-primary-header.bin').read_bytes()
        fnv = 0xcbf29ce484222325
        for byte in gpt:
            fnv = ((fnv ^ byte) * 0x100000001b3) & 0xffffffffffffffff
        need(cfg['PROBE_UFS_GPT_HASH'] == fnv, 'Boot loader targets another phone GPT')
        system_offset = ALIGN + INPUTS['root.apfs'][0]
        need(cfg['PROBE_UFS_SYSTEM_LBA'] == self.plan['gpt_partitions']['super'][0] + (self.plan['bundle_offset'] + system_offset) // 4096,
             'Boot loader system LBA differs from this plan')
        need(cfg['PROBE_UFS_SYSTEM_BYTES'] == INPUTS['system.apfs'][0] and cfg['PROBE_UFS_SYSTEM_HASH'] == 14939168018944666141,
             'Boot loader system contents differ from supplied system')
        need(cfg['PROBE_UFS_BULK_LBA'] == self.plan['gpt_partitions']['boot_a'][0] + (48 << 20) // 4096,
             'Helper is not at the planned boot A carrier location')
        original = boot_parse((self.folder / 'android-a.img').read_bytes())
        data = image.read_bytes(); parts = boot_parse(data)
        need(parts['ramdisk'] == original['ramdisk'], 'Android return ramdisk differs from this phone backup')
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(parts['kernel'])) as stream:
            blob = stream.read((128 << 20) + 1)
        need(len(blob) <= 128 << 20, 'Oversized loader/kernel payload')
        old_length, payload = struct.unpack_from('<QQ', blob, 40)
        need(old_length <= 64 << 20 and payload < len(blob), 'Invalid Android return layout')
        need(blob[0x40000:0x40000 + old_length] == gzip.decompress(original['kernel']), 'Android return kernel changed')
        at = payload + cfg['XNU_PAYLOAD_OFFSET'] + cfg['XNU_BOOT_ARGS'] - cfg['XNU_FLAT_DEST'] + 108
        need(0 <= at < len(blob) - 608, 'Boot argument location outside payload')
        words = blob[at:at + 608].split(b'\0', 1)[0].split()
        need(('loader_return_after=' + str(build['timed_runtime_seconds'])).encode() in words and b'kk9_wdt_pet=1' in words,
             'Timed return/watchdog missing from actual image')
        carrier = data[48 << 20:(48 << 20) + cfg['PROBE_UFS_BULK_BYTES']]
        need(sha(carrier) == build['carrier_sha256'], 'Helper image hash mismatch')
        helper_spec = helper_profile(sha(carrier))
        need(build.get('graphics_mode', 'opengl') == helper_spec['mode'], 'Graphics mode differs from qualified helper')
        verify_helper(cfg, helper_spec, words, redraw=build.get('redraw_mode', 'partial'),
                      refresh_hz=build.get('software_display_budget', {}).get('target_hz', 30))
        return build

    def attach_build(self, source):
        """Host-only binding; never turn old device results into fresh proof."""
        need(not (self.folder / 'candidate').exists(), 'Candidate already attached; preserve the work directory')
        build = self.validate_build(source)
        target = self.folder / 'candidate'; target.mkdir()
        for filename in ('boot-a-checkpoint.img', 'build-verification.json', 'identity-provenance.json', 'emulator-tests.json',
                         'full-system-boundary-tests.json', 'ufs-tests.json'):
            shutil.copyfile(source / filename, target / filename)
        shutil.copyfile(target / 'boot-a-checkpoint.img', target / 'boot.img')
        subprocess.run([sys.executable, '-E', str(ROOT / 'tools/vendor/avbtool.py'), 'verify_image',
                        '--image', str(target / 'boot.img')], check=True, timeout=90)
        self.validate_build(target)
        durable(target / 'attachment.json', {'plan_sha256': self.token, 'image_sha256': build['image_sha256'],
                                            'runtime_seconds': build['timed_runtime_seconds'], 'fresh_device_boot_tested': False})
        print('Attached validated build to this device plan; no phone commands issued.')

    def boot_ios(self, source=None):
        need(self.journal['phase'] == 'installed-verified' and
             self.journal['boot_test']['prefix_sha256'] == self.plan['prefixes']['installed'], 'Boot-test both Android slots after storage installation first')
        target = self.folder / 'candidate' if source is None else source.resolve()
        build = self.validate_build(target)
        if source is None:
            attached = read_json(target / 'attachment.json')
            need(attached['plan_sha256'] == self.token and attached['image_sha256'] == build['image_sha256'], 'Candidate binding changed')
        else:
            # A repeat trial may use a newly built, fully validated image without
            # replacing the installed plan's original candidate/recovery evidence.
            need(build.get('plan_sha256') == self.token, 'Trial build belongs to another plan')
        self.health('installed')
        offset, count = self.plan['bundle_offset'] // 4096, self.plan['bundle_bytes'] // 4096
        actual = self.device.shell(f'set -o pipefail; dd if=/dev/block/by-name/super bs=4096 skip={offset} count={count} 2>/dev/null | sha256sum', root=True, timeout=1800).decode().split()[0]
        need(actual == self.plan['bundle_sha256'], 'Installed system bundle changed; do not boot it')
        self.save(phase='ios-flashing', candidate_sha256=build['image_sha256'])
        self.device.run('reboot', 'bootloader')
        need(b'k6789v1_64' in self.fb('getvar', 'product'), 'Unexpected Fastboot product')
        self.fb('flash', 'boot_a', str(target / 'boot-a-checkpoint.img'))
        self.fb('set_active', 'a'); self.save(phase='ios-running'); self.fb('reboot')
        self.wait('a', build['timed_runtime_seconds'] + 360)
        try:
            log = self.device.shell('cat /sys/fs/pstore/console-ramoops-0', root=True)
            (self.folder / 'last-ios-return.txt').write_bytes(log)
        except (ValueError, OSError, subprocess.SubprocessError):
            self.save(return_log_unavailable=True)
        self.device.run('reboot', 'bootloader'); self.recover_a()

    def install(self):
        """Full staged flow for a prepared private package, starting in Fastboot."""
        need(self.journal['phase'] == 'planned', 'Use the journaled recovery/stage commands for an interrupted install')
        candidate = self.folder / 'candidate'; attached = read_json(candidate / 'attachment.json')
        build = self.validate_build(candidate)
        need(attached['plan_sha256'] == self.token and attached['image_sha256'] == build['image_sha256'],
             'A matching validated build is required before any install stage')
        for label, operation in [('hardware recovery check', self.verify_recovery),
                                 ('prepare Android B fallback', self.repair_fallback),
                                 ('boot Android B and return to A', self.test_android),
                                 ('install verified system bundle', self.install_storage),
                                 ('retest Android B and A', self.test_android),
                                 ('timed iOS trial and Android A restoration', self.boot_ios)]:
            print('Stage:', label, flush=True); operation()

    def recover_a(self):
        # Recovery must not require an already bootable/rooted Android transport.
        # Explicit --fastboot-serial binds this recovery to the selected device.
        need(b'k6789v1_64' in self.fb('getvar', 'product'), 'Unexpected Fastboot product')
        self.save(phase='restoring-a')
        self.fb('flash', 'boot_a', str(self.folder / 'android-a.img'))
        self.fb('set_active', 'a'); self.fb('reboot'); self.wait('a')
        self.health()
        current = self.read_prefix()
        if current == self.prefixes['installed']:
            phase = 'installed-verified' if self.journal.get('boot_test', {}).get('prefix_sha256') == self.plan['prefixes']['installed'] else 'storage-awaiting-boot-tests'
        elif current == self.prefixes['fallback']:
            phase = 'fallback-awaiting-boot-tests'
        else:
            phase = 'needs-metadata-recovery'
        self.save(phase=phase, normal_a_restored=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('plan', help='Host-only storage plan and bundle from private captures and exact supplied APFS inputs')
    for option in ('backup', 'root-apfs', 'system-apfs', 'out'):
        p.add_argument('--' + option, type=Path, required=True)
    for command in ('inspect', 'build-image', 'attach-build', 'install', 'verify-recovery', 'prepare-fallback', 'test-android', 'install-storage', 'rollback', 'boot-ios', 'recover-a'):
        p = sub.add_parser(command); p.add_argument('--work', type=Path, required=True)
        if command == 'build-image':
            for option in ('kernel', 'helper', 'system-apfs', 'out'):
                p.add_argument('--' + option, type=Path, required=True)
            p.add_argument('--seconds', type=int, choices=(180, 300, 900), default=300)
        elif command == 'attach-build':
            p.add_argument('--build', type=Path, required=True)
        elif command != 'inspect':
            p.add_argument('--adb', default='adb'); p.add_argument('--serial', required=True)
            p.add_argument('--fastboot', default='fastboot'); p.add_argument('--fastboot-serial', required=True)
            p.add_argument('--apply-plan', required=True, help='Exact SHA-256 printed by plan/inspect')
            if command == 'boot-ios':
                p.add_argument('--build', type=Path, help='Use a newly validated build for this same installed plan; retain the original candidate')
    args = parser.parse_args(argv)
    try:
        need(__debug__, 'Run without Python -O; imported boot tools use assertions')
        if args.command == 'plan':
            prepare(args); return 0
        with lock(args.work):
            install = Installer(args.work)
            if args.command == 'build-image':
                from build_device import build
                need(install.journal['phase'] in ('planned', 'fallback-verified', 'installed-verified'), 'Finish interrupted installation/recovery first')
                need(not (install.folder / 'candidate').exists(), 'A candidate is already attached')
                output = build(install, args.kernel.resolve(), args.helper.resolve(), args.system_apfs.resolve(), args.out, args.seconds)
                install.attach_build(output); return 0
            if args.command == 'inspect':
                print(json.dumps({'plan_sha256': install.token, 'phase': install.journal['phase'],
                                  'fallback_repair_needed': install.plan['fallback_repair_needed'],
                                  'bundle_offset': install.plan['bundle_offset'], 'bundle_bytes': install.plan['bundle_bytes'],
                                  'fresh_device_tested': False, 'boot_package_required': True}, indent=2)); return 0
            if args.command == 'attach-build':
                install.attach_build(args.build.resolve()); return 0
            need(args.apply_plan == install.token, 'Plan changed; inspect the exact plan before applying')
            need(not install.plan.get('offline_fixture'), 'Offline replay fixtures cannot execute device commands')
            install.device = Device(args.adb, args.serial)
            install.fastboot, install.boot_serial = args.fastboot, args.fastboot_serial
            need(args.serial == install.plan['serial'], 'Plan belongs to another phone')
            need(args.fastboot_serial == args.serial, 'This V33 preview requires matching ADB/Fastboot serials; do not guess an identity mapping')
            if args.command == 'boot-ios':
                install.boot_ios(args.build)
            else:
                getattr(install, args.command.replace('-', '_') if args.command != 'prepare-fallback' else 'repair_fallback')()
            print('Completed stage:', install.journal['phase'])
        return 0
    except (ValueError, OSError, KeyError, TypeError, AssertionError, ImportError, struct.error, subprocess.SubprocessError) as exc:
        print('STOP:', exc, file=sys.stderr)
        print('Keep the work directory and journal. See INSTALLER.md for recovery; do not retry a new plan over an interrupted write.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
