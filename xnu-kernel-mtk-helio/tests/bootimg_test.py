"""Host checks for image boundaries, retained Android data, and fail-closed packing."""
import gzip
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'loader'))
import bootimg_v4


def arm64(text_offset=0, size=128):
    result = bytearray(size)
    struct.pack_into('<Q', result, 8, text_offset)
    struct.pack_into('<Q', result, 16, size)
    result[56:60] = b'ARM\x64'
    return bytes(result)


def v4(kernel=None, ramdisk=b'ANDROID-RAMDISK', signed=True):
    kernel = kernel or gzip.compress(arm64())
    header = bytearray(4096)
    header[:8] = b'ANDROID!'
    struct.pack_into('<II', header, 8, len(kernel), len(ramdisk))
    struct.pack_into('<I', header, 20, 1584)
    struct.pack_into('<I', header, 40, 4)
    header[44:60] = b'console=ttyTEST\0'
    struct.pack_into('<I', header, 1580, 4096 if signed else 0)
    result = bytes(header)
    for part in (kernel, ramdisk):
        result += part + bytes((-len(part)) % 4096)
    return result + (b'S' * 4096 if signed else b'') + b'AVBf-TEST-FOOTER'


class BootV4Tests(unittest.TestCase):
    def test_android_ramdisk_and_cmdline_preserved_signature_removed(self):
        original = v4()
        replacement = b'K' * 8193
        output = bootimg_v4.replace_kernel(original, replacement,
                                           partition_size=65536, allow_unsigned=True)
        self.assertEqual(struct.unpack_from('<I', output, 8)[0], len(replacement))
        self.assertEqual(output[44:1580], original[44:1580])
        self.assertEqual(output[4096:4096 + len(replacement)], replacement)
        self.assertEqual(output[16384:16399], b'ANDROID-RAMDISK')
        self.assertEqual(struct.unpack_from('<I', output, 1580)[0], 0)
        self.assertEqual(len(output), 20480)
        self.assertNotIn(b'AVBf-TEST-FOOTER', output)

    def test_requires_explicit_unsigned_intent(self):
        with self.assertRaisesRegex(ValueError, 'unsigned'):
            bootimg_v4.replace_kernel(v4(), b'K', partition_size=65536)

    def test_rejects_invalid_inputs_and_limits(self):
        for data in (b'', v4()[:4096], v4()[:9000]):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                bootimg_v4.parse(data)
        invalid = bytearray(v4())
        struct.pack_into('<I', invalid, 20, 1580)
        with self.assertRaises(ValueError):
            bootimg_v4.parse(invalid)
        for limit in (0, -4096, 4097, 4096):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                bootimg_v4.replace_kernel(v4(), b'K', partition_size=limit, allow_unsigned=True)

    def pack(self, directory, *, offset=0, extra=()):
        source, program, target = (directory / name for name in ('stock.img', 'program.bin', 'result.img'))
        source.write_bytes(v4())
        program.write_bytes(arm64(offset))
        command = [sys.executable, str(ROOT / 'loader/chainboot.py'), str(source),
                   str(program), str(target), *extra]
        return subprocess.run(command, capture_output=True, text=True), target, source

    def test_cli_rejects_unported_text_offset_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, target, _ = self.pack(Path(tmp), offset=0x80000,
                extra=('--partition-size', '0x4000000', '--allow-unsigned'))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('text_offset', result.stderr)
            self.assertFalse(target.exists())

    def test_cli_rejects_default_v4_without_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, target, _ = self.pack(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(target.exists())

    def test_cli_preserves_stock_kernel_and_loader_protocol(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, target, source = self.pack(Path(tmp),
                extra=('--partition-size', '0x4000000', '--allow-unsigned'))
            self.assertEqual(result.returncode, 0, result.stderr)
            parts = bootimg_v4.parse(target.read_bytes())
            combined = gzip.decompress(parts['kernel'])
            self.assertEqual(combined[0x40000:], arm64())
            self.assertEqual(struct.unpack_from('<Q', combined, 0x28)[0], 128)
            self.assertGreaterEqual(struct.unpack_from('<Q', combined, 0x10)[0], len(combined))
            self.assertEqual(parts['ramdisk'], bootimg_v4.parse(source.read_bytes())['ramdisk'])

    def test_existing_v2_path_still_packs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            header = bytearray(2048)
            header[:8] = b'ANDROID!'
            kernel = gzip.compress(arm64(0x80000))
            struct.pack_into('<9I', header, 8, len(kernel), 0x40080000, 3,
                             0, 0, 0, 0, 2048, 2)
            (base / 'stock.img').write_bytes(bytes(header) + kernel + bytes((-len(kernel)) % 2048)
                                              + b'RAM' + bytes(2045))
            (base / 'program.bin').write_bytes(arm64(0x80000))
            result = subprocess.run([sys.executable, str(ROOT / 'loader/chainboot.py'),
                str(base / 'stock.img'), str(base / 'program.bin'), str(base / 'result.img')],
                capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            output = (base / 'result.img').read_bytes()
            size = struct.unpack_from('<I', output, 8)[0]
            offset = 2048 + (size + 2047) // 2048 * 2048
            self.assertEqual(output[offset:offset + 3], b'RAM')


if __name__ == '__main__':
    unittest.main()
