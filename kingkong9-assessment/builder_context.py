"""Explicit private build/test paths and argument-safe Windows/WSL compilation.

Historical scripts keep their existing defaults when no context is selected.
Fixtures are historical register values; they never certify target hardware.
"""
import json
import os
import subprocess
from pathlib import Path


def context_path(key, default):
    context = os.environ.get('KK9_BUILD_CONTEXT')
    if not context:
        return default
    data = json.loads(Path(context).read_text(encoding='utf-8'))
    return Path(data[key]).resolve()


def fixture(name, default):
    return context_path('fixtures', default.parent) / name if os.environ.get('KK9_BUILD_CONTEXT') else default


def linux(path):
    path = Path(path).resolve()
    # Ask WSL to translate, with an argument vector rather than shell interpolation.
    return subprocess.run(['wsl.exe', '-d', 'Ubuntu', '--exec', 'wslpath', '-a', str(path)],
                          check=True, capture_output=True, text=True, timeout=120).stdout.strip()


def run(*args, stdout=None):
    subprocess.run(['wsl.exe', '-d', 'Ubuntu', '--exec', *args], check=True, stdout=stdout, timeout=180)


def compile_test(output, include):
    out, inc = linux(output), linux(include)
    run('clang', '--target=aarch64-linux-gnu', '-ffreestanding', '-nostdlib', '-fno-builtin', '-fno-stack-protector',
        '-mgeneral-regs-only', '-mstrict-align', '-Os', '-Wall', '-Wextra', '-Werror', '-I' + inc,
        '-c', out + '/test.c', '-o', out + '/test.o')
    run('ld.lld', '--image-base=0', '-Ttext=0x100000', '-e', 'test_start', out + '/test.o', '-o', out + '/test.elf')
    with (output / 'symbols.txt').open('wb') as stream:
        run('nm', '-n', out + '/test.elf', stdout=stream)


def compile_probe(source, output, base):
    src, out = linux(source), linux(output)
    run('clang', '--target=aarch64-linux-gnu', '-c', src + '/xnu_probe_start.S', '-o', out + '/start.o')
    run('clang', '--target=aarch64-linux-gnu', '-ffreestanding', '-nostdlib', '-fno-builtin', '-fno-stack-protector',
        '-mgeneral-regs-only', '-mstrict-align', '-Os', '-Wall', '-Wextra', '-Werror', '-I' + out,
        '-c', src + '/xnu_probe.c', '-o', out + '/probe.o')
    common = ('ld.lld', f'--defsym=KERNEL_LOAD={base:#x}', '--defsym=TEXT_OFFSET=0', '-T', src + '/link.ld',
              out + '/start.o', out + '/probe.o')
    run(*common, '-o', out + '/probe.elf')
    run(*common, '--oformat=binary', '-o', out + '/probe.bin')
    run('clang', '--target=aarch64-linux-gnu', '-c', src + '/entry_probe_chain.S', '-o', out + '/chain.o')
    run('ld.lld', '--image-base=0', '-Ttext=0', '--oformat=binary', '-e', '_start', out + '/chain.o', '-o', out + '/chain.bin')
    with (output / 'loader-symbols.txt').open('wb') as stream:
        run('nm', '-n', out + '/probe.elf', stdout=stream)
