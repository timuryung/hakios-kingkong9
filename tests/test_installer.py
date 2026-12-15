"""Synthetic host tests only: no phone, ADB, Fastboot or live partitions."""
import copy
import hashlib
import importlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import kk9_lp as lp
import install_port as installer


def prefix_fixture():
    geometry = bytearray(4096)
    struct.pack_into('<II', geometry, 0, 0x616c4467, 52)
    struct.pack_into('<III', geometry, 40, lp.MAXIMUM, 3, 4096)
    geometry[8:40] = hashlib.sha256(geometry[:52]).digest()
    partitions, extents = bytearray(), bytearray()
    cursor, extent_index = 2048, 0
    for base in lp.ANDROID_PARTS:
        for suffix in ('_a', '_b'):
            count = int(suffix == '_a' or base == 'system')
            partitions += struct.pack('<36sIIII', (base + suffix).encode(), 1, extent_index, count, 1 if suffix == '_a' else 2)
            if count:
                extents += struct.pack('<QIQI', 8, 0, cursor, 0)
                cursor += 8; extent_index += 1
    groups = b''.join(struct.pack('<36sIQ', n, 0, size) for n, size in
                      ((b'default', 0), (b'main_a', lp.SUPER_BYTES), (b'main_b', lp.SUPER_BYTES)))
    disk = struct.pack('<QIIQ36sI', 2048, 1 << 20, 0, lp.SUPER_BYTES, b'super', 0)
    header = bytearray(256)
    struct.pack_into('<IHHI', header, 0, 0x414c5030, 10, 2, 256)
    struct.pack_into('<I', header, 128, 1)
    raw = lp.rebuild(header, [partitions, extents, groups, disk], [12, extent_index, 3, 1])
    start = bytes(4096) + geometry + geometry
    return bytes(start) + raw * 6 + bytes(lp.ALIGN - len(start) - len(raw) * 6)


def rechecksum(raw):
    data = bytearray(raw)
    size = struct.unpack_from('<I', data, 44)[0]
    data[48:80] = hashlib.sha256(data[256:256 + size]).digest()
    data[12:44] = bytes(32); data[12:44] = hashlib.sha256(data[:256]).digest()
    return bytes(data)


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.factory = prefix_fixture()
        self.fallback, _ = lp.fallback(self.factory)
        self.installed, self.offset = lp.allocation(self.fallback, lp.ALIGN)

    def test_fallback_changes_only_two_b_metadata_copies(self):
        old, new = lp.copies(self.factory), lp.copies(self.fallback)
        self.assertEqual([i for i in range(6) if old[i] != new[i]], [1, 4])
        a, b = lp.parse(old[0])['parts'], lp.parse(new[1])['parts']
        for n in lp.ANDROID_PARTS:
            self.assertEqual(a[n + '_a']['extents'], b[n + '_b']['extents'])

    def test_complete_fallback_does_not_get_rewritten(self):
        result, needed = lp.fallback(self.fallback)
        self.assertEqual(result, self.fallback); self.assertFalse(needed)

    def test_allocation_preserves_every_existing_mapping(self):
        for old, new in zip(lp.copies(self.fallback), lp.copies(self.installed)):
            before, after = lp.parse(old)['parts'], lp.parse(new)['parts']
            self.assertEqual(before, {k: v for k, v in after.items() if k != 'darwin'})
            self.assertEqual(after['darwin']['extents'], [(lp.ALIGN // 512, 0, self.offset // 512, 0)])

    def test_no_space_never_shrinks_android(self):
        with self.assertRaisesRegex(ValueError, 'Insufficient'):
            lp.allocation(self.fallback, lp.SUPER_BYTES)

    def test_existing_darwin_is_not_overwritten(self):
        with self.assertRaisesRegex(ValueError, 'Existing Darwin'):
            lp.allocation(self.installed, lp.ALIGN)

    def test_unrecognized_partial_factory_layout_is_rejected(self):
        damaged = bytearray(self.factory)
        other = lp.copies(self.installed)[2]
        for i in (2, 5):
            damaged[12288 + i * lp.MAXIMUM:12288 + (i + 1) * lp.MAXIMUM] = other
        with self.assertRaisesRegex(ValueError, 'Unrecognized'):
            lp.fallback(bytes(damaged))

    def test_primary_backup_disagreement_is_rejected(self):
        changed = bytearray(self.factory)
        changed[12288:12288 + lp.MAXIMUM] = lp.copies(self.installed)[0]
        with self.assertRaisesRegex(ValueError, 'disagree'):
            lp.copies(bytes(changed))

    def test_geometry_checksum_and_unsupported_flags(self):
        bad = bytearray(self.factory); bad[4096 + 40] ^= 1
        with self.assertRaises(ValueError):
            lp.copies(bytes(bad))
        raw = bytearray(lp.copies(self.factory)[0]); struct.pack_into('<I', raw, 128, 3)
        with self.assertRaisesRegex(ValueError, 'Virtual A/B'):
            lp.parse(rechecksum(raw))

    def test_overlapping_descriptors_even_with_correct_checksums(self):
        raw = bytearray(lp.copies(self.factory)[0]); struct.pack_into('<I', raw, 92, 0)
        with self.assertRaisesRegex(ValueError, 'descriptors'):
            lp.parse(rechecksum(raw))

    def test_overlapping_extents_even_with_correct_checksums(self):
        raw = bytearray(lp.copies(self.factory)[0])
        offset = struct.unpack_from('<I', raw, 92)[0]
        struct.pack_into('<Q', raw, 256 + offset + 24 + 12, 2048)
        with self.assertRaisesRegex(ValueError, 'Overlapping extents'):
            lp.parse(rechecksum(raw))

    def test_invalid_group_and_partition_attributes(self):
        for offset, value in ((256 + 36, 0), (256 + 48, 999)):
            raw = bytearray(lp.copies(self.factory)[0]); struct.pack_into('<I', raw, offset, value)
            with self.assertRaises(ValueError):
                lp.parse(rechecksum(raw))

    def test_transaction_writes_backups_before_primaries(self):
        current, order = bytearray(self.fallback), []
        def write(offset, data):
            order.append((offset - 12288) // lp.MAXIMUM)
            current[offset:offset + len(data)] = data
        lp.transact(lambda: bytes(current), write, lambda change: None, self.fallback, self.installed)
        self.assertEqual(order, [3, 4, 5, 0, 1, 2])
        self.assertEqual(current, self.installed)

    def test_interruptions_before_during_after_each_copy_roll_back_exactly(self):
        for boundary in ('before', 'torn', 'after'):
            for fail_index in range(6):
                with self.subTest(boundary=boundary, fail_index=fail_index):
                    current, journal = bytearray(self.fallback), {}
                    def write(offset, data):
                        index = (offset - 12288) // lp.MAXIMUM
                        if index == fail_index and boundary == 'before':
                            raise OSError('simulated unplug')
                        length = 400 if index == fail_index and boundary == 'torn' else len(data)
                        current[offset:offset + length] = data[:length]
                        if index == fail_index:
                            raise OSError('simulated unplug')
                    with self.assertRaises(OSError):
                        lp.transact(lambda: bytes(current), write, journal.update, self.fallback, self.installed)
                    def restore(offset, data):
                        current[offset:offset + len(data)] = data
                    lp.transact(lambda: bytes(current), restore, journal.update, self.fallback, self.installed,
                                pending=journal.get('pending_copy'), rollback=True)
                    self.assertEqual(current, self.fallback)

    def test_failed_readback_keeps_pending_copy(self):
        current, journal = bytearray(self.fallback), {}
        with self.assertRaisesRegex(ValueError, 'readback'):
            lp.transact(lambda: bytes(current), lambda offset, data: None, journal.update,
                        self.fallback, self.installed)
        self.assertEqual(journal['pending_copy'], 3)

    def test_foreign_change_outside_metadata_blocks_all_writes(self):
        current = bytearray(self.fallback); current[-1] ^= 1
        calls = []
        with self.assertRaisesRegex(ValueError, 'outside'):
            lp.transact(lambda: bytes(current), lambda *a: calls.append(a), lambda x: None,
                        self.fallback, self.installed)
        self.assertEqual(calls, [])

    def test_torn_copy_without_journal_cannot_be_overwritten(self):
        current = bytearray(self.fallback); current[12288 + 3 * lp.MAXIMUM + 20] ^= 1
        with self.assertRaisesRegex(ValueError, 'Foreign'):
            lp.transact(lambda: bytes(current), lambda *a: self.fail('write'), lambda x: None,
                        self.fallback, self.installed, rollback=True)

    def test_pending_copy_does_not_authorize_foreign_bytes(self):
        current = bytearray(self.fallback)
        current[12288 + 3 * lp.MAXIMUM + lp.MAXIMUM - 1] = 127
        with self.assertRaisesRegex(ValueError, 'Foreign'):
            lp.transact(lambda: bytes(current), lambda *a: self.fail('write'), lambda x: None,
                        self.fallback, self.installed, pending=3, rollback=True)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.engine = installer.Installer.__new__(installer.Installer)
        self.engine.folder = self.folder; self.engine.token = 'a' * 64
        self.engine.journal_path = self.folder / 'journal.json'
        self.engine.journal = {'plan_sha256': self.engine.token, 'phase': 'planned'}
        self.engine.plan = {'prefixes': {'fallback': 'b' * 64, 'installed': 'c' * 64}}

    def test_shared_storage_requires_prior_b_and_a_boot_tests(self):
        with self.assertRaisesRegex(ValueError, 'Prove Android B'):
            self.engine.install_storage()

    def test_fallback_repair_requires_hardware_recovery_check(self):
        with self.assertRaisesRegex(ValueError, 'verify-recovery'):
            self.engine.repair_fallback()

    def test_missing_boot_build_prevents_storage_install(self):
        self.engine.journal.update(phase='fallback-verified', boot_test={'prefix_sha256': 'b' * 64})
        with patch.object(self.engine, 'health') as health:
            with self.assertRaises(OSError):
                self.engine.install_storage()
            health.assert_not_called()

    def test_ios_boot_requires_post_install_android_tests(self):
        self.engine.journal['phase'] = 'storage-awaiting-boot-tests'
        with self.assertRaisesRegex(ValueError, 'Boot-test both'):
            self.engine.boot_ios()

    def test_unjournaled_rollback_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'No journaled'):
            self.engine.rollback()

    def test_repeat_trial_rejects_other_plan_before_any_phone_operation(self):
        self.engine.journal.update(phase='installed-verified', boot_test={'prefix_sha256': 'c' * 64})
        with patch.object(self.engine, 'validate_build', return_value={'plan_sha256': 'wrong'}), \
             patch.object(self.engine, 'health') as health, patch.object(self.engine, 'fb') as fb:
            with self.assertRaisesRegex(ValueError, 'another plan'):
                self.engine.boot_ios(self.folder / 'new-build')
            health.assert_not_called(); fb.assert_not_called()

    def test_repeat_trial_keeps_candidate_and_restores_a_after_three_minutes(self):
        from unittest.mock import Mock
        self.engine.journal.update(phase='installed-verified', boot_test={'prefix_sha256': 'c' * 64})
        self.engine.plan.update(bundle_offset=4096, bundle_bytes=4096, bundle_sha256='d' * 64)
        self.engine.device = Mock()
        self.engine.device.shell.side_effect = [('d' * 64 + '  -').encode(), b'trial-return-log']
        candidate = self.folder / 'candidate'; candidate.mkdir(); (candidate / 'saved').write_bytes(b'original')
        target = self.folder / 'new-build'
        report = {'plan_sha256': self.engine.token, 'image_sha256': 'e' * 64, 'timed_runtime_seconds': 180}
        with patch.object(self.engine, 'validate_build', return_value=report), \
             patch.object(self.engine, 'health'), patch.object(self.engine, 'fb', return_value=b'k6789v1_64') as fb, \
             patch.object(self.engine, 'wait') as wait, patch.object(self.engine, 'recover_a') as recover:
            self.engine.boot_ios(target)
        wait.assert_called_once_with('a', 540)
        recover.assert_called_once_with()
        self.assertEqual((candidate / 'saved').read_bytes(), b'original')
        self.assertEqual((self.folder / 'last-ios-return.txt').read_bytes(), b'trial-return-log')
        self.assertEqual([c.args for c in fb.call_args_list if c.args[0] == 'flash'],
                         [('flash', 'boot_a', str(target.resolve() / 'boot-a-checkpoint.img'))])

    def test_verified_b_fallback_is_not_removed(self):
        self.engine.journal.update(operation='fallback', phase='fallback-verified', before='factory', after='fallback')
        with self.assertRaisesRegex(ValueError, 'Do not remove'):
            self.engine.rollback()

    def test_rollback_requires_android_a_restoration(self):
        self.engine.journal.update(operation='storage', phase='ios-running')
        with self.assertRaisesRegex(ValueError, 'Restore normal A'):
            self.engine.rollback()

    def test_journal_is_durable_and_bound_to_plan(self):
        self.engine.save(phase='bundle-write', pending_copy=None)
        data = installer.read_json(self.engine.journal_path)
        self.assertEqual(data['plan_sha256'], self.engine.token)
        self.assertEqual(data['phase'], 'bundle-write')

    def test_no_fastboot_flash_of_slot_b_or_shared_partitions(self):
        # Exercise real recovery command construction with only transport/waits mocked.
        self.engine.plan.update(boot_a_sha256='d' * 64)
        self.engine.prefixes = {'installed': b'installed', 'fallback': b'fallback'}
        with patch.object(self.engine, 'fb', return_value=b'product: k6789v1_64') as fb, \
             patch.object(self.engine, 'wait'), patch.object(self.engine, 'health'), \
             patch.object(self.engine, 'read_prefix', return_value=b'installed'):
            self.engine.recover_a()
        self.assertEqual([call.args[:2] for call in fb.call_args_list],
                         [('getvar', 'product'), ('flash', 'boot_a'), ('set_active', 'a'), ('reboot',)])

    def test_full_install_requires_candidate_before_any_reboot_or_write(self):
        with patch.object(self.engine, 'verify_recovery') as recovery:
            with self.assertRaises(OSError):
                self.engine.install()
            recovery.assert_not_called()

    def test_install_stage_order_stops_at_failed_android_boot(self):
        candidate = self.folder / 'candidate'; candidate.mkdir()
        installer.durable(candidate / 'attachment.json', {'plan_sha256': self.engine.token, 'image_sha256': 'e' * 64})
        calls = []
        def fail():
            calls.append('test'); raise ValueError('B did not boot')
        with patch.object(self.engine, 'validate_build', return_value={'image_sha256': 'e' * 64}), \
             patch.object(self.engine, 'verify_recovery', side_effect=lambda: calls.append('recovery')), \
             patch.object(self.engine, 'repair_fallback', side_effect=lambda: calls.append('fallback')), \
             patch.object(self.engine, 'test_android', side_effect=fail), \
             patch.object(self.engine, 'install_storage') as storage, patch.object(self.engine, 'boot_ios') as boot:
            with self.assertRaisesRegex(ValueError, 'B did not boot'):
                self.engine.install()
            storage.assert_not_called(); boot.assert_not_called()
        self.assertEqual(calls, ['recovery', 'fallback', 'test'])


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'bundle'
        self.inputs = {'root.apfs': (4096, lp.sha(b'r' * 4096)), 'system.apfs': (4096, lp.sha(b's' * 4096))}
        self.manifest = {'bytes': 2 * lp.ALIGN, 'segments': [
            {'name': 'root.apfs', 'offset': lp.ALIGN, 'bytes': 4096, 'sha256': self.inputs['root.apfs'][1]},
            {'name': 'system.apfs', 'offset': lp.ALIGN + 4096, 'bytes': 4096, 'sha256': self.inputs['system.apfs'][1]}]}
        raw = json.dumps(self.manifest).encode()
        header = b'HKUFS001' + struct.pack('<II', 1, len(raw)) + hashlib.sha256(raw).digest()
        self.data = header + bytes(4096 - len(header)) + raw + bytes(lp.ALIGN - 4096 - len(raw))
        self.data += b'r' * 4096 + b's' * 4096 + bytes(lp.ALIGN - 8192)
        self.path.write_bytes(self.data)

    def test_valid_bundle_segments_and_padding(self):
        with patch.object(installer, 'INPUTS', self.inputs):
            installer.verify_bundle(self.path, self.manifest)

    def test_corrupt_segment_and_tail_are_rejected(self):
        for index in (lp.ALIGN + 10, len(self.data) - 1):
            data = bytearray(self.data); data[index] ^= 1; self.path.write_bytes(data)
            with patch.object(installer, 'INPUTS', self.inputs), self.assertRaises(ValueError):
                installer.verify_bundle(self.path, self.manifest)

    def test_truncation_or_changed_manifest_is_rejected(self):
        self.path.write_bytes(self.data[:-1])
        with self.assertRaises(ValueError):
            installer.verify_bundle(self.path, self.manifest)
        self.path.write_bytes(self.data)
        changed = copy.deepcopy(self.manifest); changed['segments'][1]['offset'] += 4096
        with self.assertRaises(ValueError):
            installer.verify_bundle(self.path, changed)


if __name__ == '__main__':
    unittest.main()
