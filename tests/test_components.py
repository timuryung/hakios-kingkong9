"""Network/filesystem fixtures only; no live download, build, or phone writes."""
import hashlib
import importlib.util
import io
import json
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from argparse import Namespace
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import component_download as download
import component_linux as recipe
import component_release as release
import setup_port

spec = importlib.util.spec_from_file_location('mkapfs_bounded', ROOT / 'xnu-kernel-mtk-helio/tools/apfs/mkapfs.py')
apfs = importlib.util.module_from_spec(spec); spec.loader.exec_module(apfs)


class Response(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data); self.status = status; self.headers = headers or {}

    def geturl(self): return 'https://updates.cdn-apple.com/test'


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'component.dmg'
        self.data = b'known component bytes' * 20
        self.record = {'bytes': len(self.data), 'sha256': hashlib.sha256(self.data).hexdigest()}

    def zip_fixture(self, method):
        compressor = zlib.compressobj(wbits=-15)
        payload = compressor.compress(self.data) + compressor.flush() if method else self.data
        name = b'image.dmg'; header = bytearray(30)
        header[:4] = b'PK\x03\x04'; struct.pack_into('<HH', header, 6, 0, method)
        struct.pack_into('<HH', header, 26, len(name), 0)
        archive = bytes(header) + name + payload
        record = {**self.record, 'zip_header_offset': 0, 'method': method, 'compressed_bytes': len(payload), 'member': name.decode()}
        calls = []
        def opener(request, **kwargs):
            bounds = request.headers['Range'].split('=')[1]
            first, last = map(int, bounds.split('-')); calls.append((first, last))
            return Response(archive[first:last + 1], 206, {'Content-Range': f'bytes {first}-{last}/{len(archive)}',
                                                        'Content-Length': str(last - first + 1)})
        return {'url': 'https://updates.cdn-apple.com/test', 'archive_bytes': len(archive)}, record, opener, calls

    def test_stored_and_deflated_members_match_pinned_hash(self):
        for method in (0, 8):
            archive, record, opener, calls = self.zip_fixture(method)
            download.fetch_member(archive, record, self.path, opener=opener)
            self.assertEqual(self.path.read_bytes(), self.data)
            self.assertEqual(len(calls), 3)
            self.path.unlink()

    def test_stored_member_resumes_partial_transfer(self):
        archive, record, opener, calls = self.zip_fixture(0)
        self.path.with_name(self.path.name + '.part').write_bytes(self.data[:17])
        download.fetch_member(archive, record, self.path, opener=opener)
        self.assertEqual(calls[-1][0], 30 + len('image.dmg') + 17)

    def test_ignored_range_response_is_rejected(self):
        response = Response(b'full archive', 200)
        with self.assertRaisesRegex(ValueError, 'range'):
            download.open_checked('https://updates.cdn-apple.com/test', start=0, end=3, total=100,
                                  opener=lambda *a, **k: response)
        self.assertTrue(response.closed)

    def test_wrong_range_header_is_rejected(self):
        with self.assertRaises(ValueError):
            download.open_checked('https://updates.cdn-apple.com/test', start=0, end=3, total=100,
                opener=lambda *a, **k: Response(b'abcd', 206, {'Content-Range': 'bytes 4-7/100'}))

    def test_https_host_policy_rejects_other_hosts_and_credentials(self):
        for url in ('http://updates.cdn-apple.com/test', 'https://evil.example/image',
                    'https://user:password@github.com/test', 'https://github.com:444/test', 'https://github.com.evil.example/test'):
            self.assertFalse(download.allowed(url))

    def test_checksum_failure_never_publishes_download(self):
        with self.assertRaisesRegex(ValueError, 'checksum'):
            download.fetch_file('https://github.com/test', self.record, self.path,
                                opener=lambda *a, **k: Response(b'x' * len(self.data)))
        self.assertFalse(self.path.exists())

    def test_truncated_and_oversized_downloads_are_rejected(self):
        for data in (self.data[:-1], self.data + b'x'):
            with self.assertRaises(ValueError):
                download.fetch_file('https://github.com/test', self.record, self.path,
                                    opener=lambda *a, **k: Response(data))
            self.assertFalse(self.path.exists())

    def test_offline_cache_requires_hash_verification(self):
        with self.assertRaisesRegex(ValueError, 'Offline'):
            download.fetch_file('https://github.com/test', self.record, self.path, offline=True)
        self.path.write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'hash/size'):
            download.fetch_file('https://github.com/test', self.record, self.path, offline=True)
        self.path.write_bytes(self.data)
        self.assertEqual(download.fetch_file('https://github.com/test', self.record, self.path, offline=True), self.path)

    def test_member_name_mismatch_stops_before_payload(self):
        archive, record, opener, calls = self.zip_fixture(0); record['member'] = 'other.dmg'
        with self.assertRaisesRegex(ValueError, 'member name'):
            download.fetch_member(archive, record, self.path, opener=opener)
        self.assertEqual(len(calls), 2)

    def test_deflate_expansion_cannot_exceed_expected_size(self):
        archive, record, opener, calls = self.zip_fixture(8); record['bytes'] = 1
        with self.assertRaisesRegex(ValueError, 'exceeds'):
            download.fetch_member(archive, record, self.path, opener=opener)
        self.assertFalse(self.path.exists())

    def test_kit_path_traversal_is_never_extracted(self):
        with zipfile.ZipFile(self.path, 'w') as archive:
            archive.writestr('manifest.json', '{"schema":1}')
            archive.writestr('../escape', 'bad')
        with self.assertRaisesRegex(ValueError, 'Unexpected kit'):
            download.read_kit(self.path)

    def test_kit_blob_corruption_is_rejected(self):
        with zipfile.ZipFile(self.path, 'w') as archive:
            archive.writestr('manifest.json', '{"schema":1}')
            archive.writestr('blobs/' + '0' * 64, 'bad')
        with self.assertRaisesRegex(ValueError, 'blob hash'):
            download.read_kit(self.path)


class RecipeTests(unittest.TestCase):
    def test_streamed_copy_publishes_only_verified_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source'; destination=Path(directory)/'destination'
            data=b'x'*(2*(1<<20)+17); source.write_bytes(data)
            expected={'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
            setup_port.copy_component(source,destination,expected)
            self.assertEqual(destination.read_bytes(),data)
            self.assertEqual(source.read_bytes(),data)
            self.assertFalse(destination.with_suffix('.part').exists())

    def test_copy_hash_failure_never_publishes_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source'; destination=Path(directory)/'destination';source.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                setup_port.copy_component(source,destination,{'bytes':3,'sha256':'0'*64})
            self.assertFalse(destination.exists())

    def test_copy_size_failure_stops_before_output_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source'; destination=Path(directory)/'destination';source.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'size mismatch'):
                setup_port.copy_component(source,destination,{'bytes':4,'sha256':'0'*64})
            self.assertFalse(destination.exists());self.assertFalse(destination.with_suffix('.part').exists())

    def test_copy_does_not_overwrite_existing_partial(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source'; destination=Path(directory)/'destination';source.write_bytes(b'new')
            partial=destination.with_suffix('.part');partial.write_bytes(b'old')
            with self.assertRaises(FileExistsError):
                setup_port.copy_component(source,destination,{'bytes':3,'sha256':'0'*64})
            self.assertEqual(partial.read_bytes(),b'old');self.assertFalse(destination.exists())

    def test_bad_tree_paths_are_rejected(self):
        for name in ('/absolute', '../escape', 'dir/../file', 'dir\\file', 'dir//file', ''):
            with self.assertRaises(ValueError): recipe.safe_name(name)

    def test_child_of_symlink_is_rejected_before_tree_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'root'
            records = {'link': {'type': 'symlink', 'mode': 0o777, 'target': '/outside'},
                       'link/file': {'type': 'file', 'mode': 0o644}}
            with self.assertRaisesRegex(ValueError, 'parent'):
                recipe.restore_tree(target, records, {})
            self.assertFalse(target.exists())

    def test_unqualified_kernel_cannot_be_exported(self):
        with self.assertRaisesRegex(ValueError, 'Unqualified'):
            release.public_kernel(b'unknown kernel')

    def kernel_fixture(self):
        data = bytearray(2048)
        struct.pack_into('<I', data, 16, 1)
        struct.pack_into('<II', data, 32, 0x19, 232)
        struct.pack_into('<I', data, 32 + 64, 2)
        for i, (name, offset, size) in enumerate(((b'__const', 512, 512), (b'__cstring', 1024, 256))):
            at = 32 + 72 + i * 80
            data[at:at + len(name)] = name; data[at + 16:at + 22] = b'__TEXT'
            struct.pack_into('<Q', data, at + 40, size); struct.pack_into('<I', data, at + 48, offset)
        version = b'Darwin Kernel Version 22.5.0: fixture build timestamp; builduser:xnu-8796-kingkong9/BUILD/obj/DEVELOPMENT_ARM64_BCM2837'
        for at in (512, 700): data[at:at + len(version)] = version
        data[900:909] = b'builduser'
        path = b'/home/builduser/xnu-8796/osfmk/test.c'
        data[1024:1024 + len(path)] = path
        return bytes(data)

    def test_public_kernel_changes_only_recorded_metadata(self):
        original = self.kernel_fixture()
        with patch.object(release, 'REFERENCE_KERNEL', download.hashlib.sha256(original).hexdigest()):
            result, proof = release.public_kernel(original)
        self.assertEqual(len(result), len(original))
        self.assertNotIn(b'builduser', result)
        allowed = {i for start, end in proof['metadata_ranges'] for i in range(start, end)}
        self.assertTrue(all(a == b or i in allowed for i, (a, b) in enumerate(zip(original, result))))
        self.assertFalse(proof['native_tested'])

    def test_unexpected_private_identity_stops_kernel_export(self):
        original = self.kernel_fixture() + b'builduser'
        with patch.object(release, 'REFERENCE_KERNEL', download.hashlib.sha256(original).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'identity remains'):
                release.public_kernel(original)

    def test_component_only_cannot_authorize_install(self):
        with patch.object(setup_port, 'execute') as execute:
            self.assertEqual(setup_port.main(['--work', 'private', '--components-only', '--install']), 1)
            execute.assert_not_called()

    @unittest.skipUnless(sys.platform == 'win32', 'Windows orchestration entry point')
    def test_components_only_never_opens_device_or_installer(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(setup_port, 'session', return_value=Path(directory)), \
                patch.object(setup_port, 'lock', return_value=nullcontext()), \
                patch.object(setup_port, 'components', return_value=Path(directory)), \
                patch.object(setup_port, 'Device') as device, \
                patch.object(setup_port, 'Installer') as installer, \
                patch.object(setup_port, 'build') as build:
            setup_port.execute(Namespace(work=Path(directory), offline=True, components_only=True))
            device.assert_not_called(); installer.assert_not_called(); build.assert_not_called()

    def test_foreign_setup_workspace_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, 'not a setup workspace'):
                setup_port.session(Path(directory))

    def test_changed_release_workspace_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'setup-session.json').write_text('{"component_lock_sha256":"wrong"}')
            with self.assertRaisesRegex(ValueError, 'release changed'):
                setup_port.session(Path(directory))

    def test_bounded_compression_preserves_order(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(apfs.bounded_map(pool, lambda n: n * n, range(100), 4)), [n * n for n in range(100)])

    def test_bounded_compression_does_not_submit_entire_input(self):
        class Future:
            def __init__(self, value): self.value = value
            def result(self): return self.value
        class Pool:
            submitted = 0
            def submit(self, function, value): self.submitted += 1; return Future(function(value))
        pool = Pool(); iterator = apfs.bounded_map(pool, lambda n: n, range(10000), 4)
        self.assertEqual(next(iterator), 0); self.assertEqual(pool.submitted, 4)
        self.assertEqual(next(iterator), 1); self.assertEqual(pool.submitted, 5)
        iterator.close()


if __name__ == '__main__':
    unittest.main()
