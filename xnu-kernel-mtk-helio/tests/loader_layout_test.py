"""Cross-link the real loader: entry offsets, stack ownership and overflow guards.

These are host layout checks, not execution or device-boot tests.
"""
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(all(shutil.which(t) for t in ('clang', 'ld.lld', 'nm')),
                     'needs clang, ld.lld and nm for ARM64 layout checks')
class LoaderLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.out = Path(cls.temp.name)
        cls.run_command([sys.executable, 'tools/boards.py', '--alone', '--devices',
                         'tests/devices', '--soc-dir', 'tests/soc', 'gen', '--out', str(cls.out)])
        (cls.out / 'touchfw.h').write_text(
            '#include <stdint.h>\n#define TOUCH_FW_SIZE 0u\n#define TOUCH_FW_FLAG 0u\n'
            'static const uint8_t touch_fw[1] = { 0 };\n')
        (cls.out / 'font8x16.h').write_text('static const unsigned char font8x16[95][16] = { { 0 } };\n')
        # Synthetic diagnostic locations, used only to cross-link the stand-in.
        with (cls.out / 'phone-a/hakios_platform.h').open('a') as header:
            header.write('\n#define HAKIOS_FBDIAG_MARKER 0x4e0df000ULL\n'
                         '#define HAKIOS_FBDIAG_PROBES { 0xa1000000ULL }\n')
        cls.flags = ['clang', '--target=aarch64-linux-gnu', '-ffreestanding', '-nostdlib',
                     '-fno-builtin', '-mgeneral-regs-only', '-mstrict-align', '-Os',
                     '-I' + str(cls.out / 'phone-a'), '-I' + str(cls.out)]

    @classmethod
    def run_command(cls, command):
        return subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)

    def compile_loader(self, address, diagnostic=False):
        header = self.out / 'phone-a/hakios_platform.h'
        text = header.read_text()
        import re
        text = re.sub(r'(#define HAKIOS_LOADER_KERNEL_LOAD\s+)0x[0-9a-f]+ULL',
                      lambda m: m[1] + hex(address) + 'ULL', text)
        header.write_text(text)
        sources = [('loader/fbdiag_start.S', 'start.o'), ('loader/fbdiag.c', 'loader.o')] if diagnostic else [
            ('loader/start.S', 'start.o'), ('loader/mtkloader.c', 'loader.o')]
        for source, target in sources:
            self.run_command(self.flags + ['-c', source, '-o', str(self.out / target)])

    def link(self, address, offset, binary=False, extra=()):
        output = self.out / ('loader.bin' if binary else 'loader.elf')
        command = ['ld.lld', '--defsym=KERNEL_LOAD=' + hex(address),
                   '--defsym=TEXT_OFFSET=' + hex(offset), '-T', 'loader/link.ld',
                   str(self.out / 'start.o'), str(self.out / 'loader.o'), *extra,
                   '-o', str(output)]
        if binary:
            command += ['--oformat', 'binary']
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True), output

    def test_zero_and_legacy_offset(self):
        self.check_layout(diagnostic=False)

    def test_diagnostic_zero_and_legacy_offset(self):
        self.check_layout(diagnostic=True)

    def check_layout(self, diagnostic):
        for address, offset in [(0x40000000, 0), (0x41080000, 0x80000)]:
            with self.subTest(offset=offset):
                self.compile_loader(address, diagnostic)
                result, elf = self.link(address, offset)
                self.assertEqual(result.returncode, 0, result.stderr)
                symbols = {}
                for line in self.run_command(['nm', '-n', str(elf)]).stdout.splitlines():
                    fields = line.split()
                    if len(fields) == 3:
                        symbols[fields[2]] = int(fields[0], 16)
                result, binary = self.link(address, offset, binary=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                image = binary.read_bytes()
                self.assertEqual(image[56:60], b'ARM\x64')
                self.assertEqual(struct.unpack_from('<Q', image, 8)[0], offset)
                previous = symbols['__bss_end']
                for name in ('main', 'fault', 'watcher'):
                    bottom, top = (symbols[f'__{name}_stack_{side}'] for side in ('bottom', 'top'))
                    self.assertGreaterEqual(bottom, previous)
                    self.assertEqual(bottom % 16, 0)
                    self.assertEqual(top - bottom, 0x8000)
                    if not diagnostic or name != 'watcher':
                        self.assertIn(struct.pack('<Q', top), image)  # assembly's resolved literal
                    previous = top
                self.assertLessEqual(previous, address + 0x40000)
                self.assertEqual(symbols['_start'], address)
                self.assertLessEqual(len(image), symbols['__main_stack_bottom'] - address)

    def test_rejects_overlap_and_misaligned_entry(self):
        self.compile_loader(0x40000000)
        result, _ = self.link(0x40000000, 0x80000)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('2 MiB aligned', result.stderr)
        source = self.out / 'overflow.S'
        source.write_text('.section .bss\n.space 0x40000\n')
        obj = self.out / 'overflow.o'
        self.run_command(self.flags + ['-c', str(source), '-o', str(obj)])
        result, _ = self.link(0x40000000, 0, extra=[str(obj)])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('overlap Android', result.stderr)


if __name__ == '__main__':
    unittest.main()
