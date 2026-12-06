"""Synthetic builder rejection and binding tests; never access a phone."""
import copy
import contextlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import build_device as builder
import builder_context
import install_port


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads((builder.PROFILE / 'profile.json').read_text())

    def test_target_gpt_and_storage_addresses_are_recomputed(self):
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory)
            (backup / 'gpt-primary-header.bin').write_bytes(b'A' * 4096)
            plan = {'gpt_partitions': {'super': [1000, 9999999], 'boot_a': [7000, 23383]}, 'bundle_offset': 8 << 20}
            cfg = builder.target_config(plan, backup, self.profile)
            self.assertEqual(cfg['PROBE_UFS_GPT_HASH'], builder.fnv(b'A' * 4096))
            self.assertEqual(cfg['PROBE_UFS_SYSTEM_LBA'], 1000 + (13 << 20) // 4096)
            self.assertEqual(cfg['PROBE_UFS_BULK_LBA'], 7000 + (48 << 20) // 4096)
            (backup / 'gpt-primary-header.bin').write_bytes(b'B' * 4096)
            self.assertNotEqual(cfg['PROBE_UFS_GPT_HASH'], builder.target_config(plan, backup, self.profile)['PROBE_UFS_GPT_HASH'])
            self.assertNotIn('PROBE_UFS_GPT_HASH', self.profile['config'])

    def test_read10_address_overflow_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory); (backup / 'gpt-primary-header.bin').write_bytes(bytes(4096))
            with self.assertRaisesRegex(ValueError, r'READ\(10\)'):
                builder.target_config({'gpt_partitions': {'super': [1 << 32, 0], 'boot_a': [100, 0]}, 'bundle_offset': 0}, backup, self.profile)

    def test_hardware_fingerprint_ignores_only_separately_checked_nodes(self):
        nodes = {'/soc/gpu': {'reg': b'known'}, '/chosen': {'serial': b'one'}, '/memory': {'reg': b'one'}, '/reserved-memory/x': {'reg': b'one'}}
        other = copy.deepcopy(nodes)
        for name in ('/chosen', '/memory', '/reserved-memory/x'):
            other[name] = {'reg': b'two'}
        self.assertEqual(builder.hardware_hash(nodes), builder.hardware_hash(other))
        other['/soc/gpu']['reg'] = b'unknown'
        self.assertNotEqual(builder.hardware_hash(nodes), builder.hardware_hash(other))

    def test_memory_requires_both_dt_and_iomem_coverage(self):
        memory = ([(0x1000, 0x10000)], [(0x1000, 0x8000)], [], (0x20000, 4096), 0x1000)
        builder.check_window(0x2000, 0x2000, memory)
        with self.assertRaisesRegex(ValueError, 'System RAM'):
            builder.check_window(0x8000, 0x2000, memory)

    def test_reserved_and_initrd_collisions_rejected(self):
        memory = ([(0x1000, 0x10000)], [(0x1000, 0x10000)], [(0x3000, 4096, 'FDT reservation table')], (0x6000, 4096), 0x1000)
        with self.assertRaisesRegex(ValueError, 'reservation'):
            builder.check_window(0x2000, 0x2000, memory)
        with self.assertRaisesRegex(ValueError, 'initrd'):
            builder.check_window(0x5000, 0x2000, memory)

    def test_only_saved_android_rodata_exception_allowed(self):
        memory = ([(0x1000, 0x10000)], [(0x1000, 0x10000)], [(0x3000, 4096, 'iomem reserved')], (0x20000, 4096), 0x1000)
        builder.check_window(0x1000, 0x5000, memory, android_bytes=0x4000)
        with self.assertRaisesRegex(ValueError, 'reserved'):
            builder.check_window(0x1000, 0x5000, memory, android_bytes=0x2000)
        with self.assertRaisesRegex(ValueError, 'reserved'):
            builder.check_window(0x2000, 0x4000, memory, android_bytes=0x8000)

    def test_zeroed_iomem_capture_rejected(self):
        nodes = {'/memory': {'reg': struct.pack('>QQ', 0x1000, 0x10000)}, '/reserved-memory': {},
                 '/chosen': {'linux,initrd-start': (0x2000).to_bytes(8, 'big'), 'linux,initrd-end': (0x3000).to_bytes(8, 'big')}}
        dtb = bytearray(64); struct.pack_into('>I', dtb, 16, 40)
        with self.assertRaisesRegex(ValueError, 'root-readable'):
            builder.memory_map(dtb, nodes, '00000000-00000000 : System RAM\n00000000-00000000 : Kernel code')

    def test_identity_must_be_captured_and_valid_unicast(self):
        with tempfile.TemporaryDirectory() as directory:
            backup = Path(directory)
            (backup / 'backup-manifest.json').write_text(json.dumps({'files': {}}))
            with self.assertRaisesRegex(ValueError, 'Recapture'):
                builder.identity(backup)
            (backup / 'backup-manifest.json').write_text(json.dumps({'files': {'wifi-address.txt': {}}}))
            for address in ('garbage', '01:10:20:30:40:50', '00:00:00:00:00:00', '02:00:00:00:00:00'):
                (backup / 'wifi-address.txt').write_text(address)
                with self.assertRaises(ValueError): builder.identity(backup)
            (backup / 'wifi-address.txt').write_text('02:10:20:30:40:50\n')
            self.assertEqual(builder.identity(backup), bytes.fromhex('021020304050'))

    def test_unqualified_kernel_stops_before_flattening(self):
        with self.assertRaisesRegex(ValueError, 'Unqualified XNU'):
            builder.flatten(b'wrong', self.profile, {}, {}, bytes(6), 300)

    def test_compiler_paths_are_arguments_not_shell_code(self):
        output = Path('some output'); source = Path('source')
        with patch.object(builder_context, 'linux', side_effect=["/mnt/c/a ' $(echo secret)", '/mnt/d/build space']), \
             patch.object(builder_context, 'run') as run, patch.object(Path, 'open'):
            builder_context.compile_probe(source, output, 0x40000000)
        for call in run.call_args_list:
            self.assertNotIn('bash', call.args)
            self.assertNotIn('sh', call.args)
        self.assertIn("/mnt/c/a ' $(echo secret)/xnu_probe.c", run.call_args_list[1].args)

    def test_context_is_explicit_and_does_not_modify_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(builder_context.context_path('output', Path('old')), Path('old'))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'context.json'; path.write_text(json.dumps({'output': directory}))
            with patch.dict(os.environ, {'KK9_BUILD_CONTEXT': str(path)}):
                self.assertEqual(builder_context.context_path('output', Path('old')), Path(directory).resolve())

    def test_wsl_explicitly_bypasses_the_linux_shell(self):
        with patch.object(builder_context.subprocess, 'run') as run:
            builder_context.run('clang', "a ' $(literal)")
        self.assertEqual(run.call_args.args[0], ['wsl.exe', '-d', 'Ubuntu', '--exec', 'clang', "a ' $(literal)"])

    def test_build_image_cli_never_attaches_failed_build_or_accesses_device(self):
        with tempfile.TemporaryDirectory() as directory:
            from unittest.mock import Mock
            install = Mock(folder=Path(directory), journal={'phase': 'planned'})
            arguments = ['build-image', '--work', directory, '--kernel', 'kernel.macho',
                         '--helper', 'helper.apfs', '--system-apfs', 'system.apfs', '--out', directory + '/build']
            with patch.object(install_port, 'lock', return_value=contextlib.nullcontext()), \
                 patch.object(install_port, 'Installer', return_value=install), \
                 patch.object(install_port, 'Device', side_effect=AssertionError('Unexpected device access')), \
                 patch.object(builder, 'build', side_effect=ValueError('synthetic failed suite')):
                self.assertEqual(install_port.main(arguments), 1)
            install.attach_build.assert_not_called()

    def test_build_image_cli_attaches_success_without_device_arguments(self):
        with tempfile.TemporaryDirectory() as directory:
            from unittest.mock import Mock
            install = Mock(folder=Path(directory), journal={'phase': 'planned'})
            output = Path(directory) / 'build'
            arguments = ['build-image', '--work', directory, '--kernel', 'kernel.macho',
                         '--helper', 'helper.apfs', '--system-apfs', 'system.apfs', '--out', str(output)]
            with patch.object(install_port, 'lock', return_value=contextlib.nullcontext()), \
                 patch.object(install_port, 'Installer', return_value=install), \
                 patch.object(install_port, 'Device', side_effect=AssertionError('Unexpected device access')), \
                 patch.object(builder, 'build', return_value=output):
                self.assertEqual(install_port.main(arguments), 0)
            install.attach_build.assert_called_once_with(output)


class IsolatedImageSuiteTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.out = Path(self.temporary.name)
        (self.out / 'boot-a-checkpoint.img').write_bytes(b'synthetic-image')
        self.image_hash = builder.digest_file(self.out / 'boot-a-checkpoint.img')
        self.cases = sorted(builder.IMAGE_CASES)
        self.executed = []
        self.bad_hash = False
        self.fail = False

    def subprocess(self, command, **kwargs):
        if '--list-cases' in command:
            return subprocess.CompletedProcess(command, 0, json.dumps(self.cases))
        case = command[command.index('--case') + 1]
        self.executed.append(case)
        if self.fail:
            raise subprocess.CalledProcessError(1, command)
        target = self.out / 'emulator-cases/device-builder' / (case + '.json')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({'image_sha256': 'wrong' if self.bad_hash else self.image_hash,
                                     'tests': [{'case': case, 'passed': True}]}))
        return subprocess.CompletedProcess(command, 0)

    def test_all_nine_fresh_process_results_are_required(self):
        with patch.object(builder.subprocess, 'run', side_effect=self.subprocess):
            builder.run_image_suite(self.out, {})
        report = json.loads((self.out / 'emulator-tests.json').read_text())
        self.assertEqual(self.executed, self.cases)
        self.assertEqual(len(report['tests']), 9)
        self.assertTrue(report['isolated_case_processes'])
        self.assertFalse(report['actual_hardware_proven'])

    def test_duplicate_discovery_cannot_fake_coverage(self):
        self.cases[-1] = self.cases[0]
        with patch.object(builder.subprocess, 'run', side_effect=self.subprocess), self.assertRaisesRegex(ValueError, 'coverage'):
            builder.run_image_suite(self.out, {})
        self.assertFalse(self.executed)

    def test_failure_never_writes_full_suite_success(self):
        self.fail = True
        with patch.object(builder.subprocess, 'run', side_effect=self.subprocess), self.assertRaises(subprocess.CalledProcessError):
            builder.run_image_suite(self.out, {})
        self.assertEqual(len(self.executed), 1)
        self.assertFalse((self.out / 'emulator-tests.json').exists())

    def test_other_image_results_are_rejected(self):
        self.bad_hash = True
        with patch.object(builder.subprocess, 'run', side_effect=self.subprocess), self.assertRaisesRegex(ValueError, 'result'):
            builder.run_image_suite(self.out, {})
        self.assertFalse((self.out / 'emulator-tests.json').exists())

    def test_existing_case_results_are_not_reused(self):
        target = self.out / 'emulator-cases/device-builder' / (self.cases[0] + '.json')
        target.parent.mkdir(parents=True); target.write_text('{}')
        with patch.object(builder.subprocess, 'run', side_effect=self.subprocess), self.assertRaisesRegex(ValueError, 'stale'):
            builder.run_image_suite(self.out, {})
        self.assertFalse(self.executed)


if __name__ == '__main__':
    unittest.main()
