#!/bin/bash
set -euo pipefail
root='/path/to/kingkong9-workspace'
repo='/home/port-builder/hakios-kingkong9'
tree='/home/port-builder/xnu-8796-kingkong9'
python3 - <<'PY'
from pathlib import Path
import time
tree=Path('/home/port-builder/xnu-8796-kingkong9').resolve()
cache=tree/'tools/lldbmacros/core/__pycache__'
if cache.exists():
    assert cache.resolve().is_relative_to(tree)
    assert all(f.is_file() and f.suffix=='.pyc' for f in cache.iterdir())
    cache.rename(Path('/home/port-builder/hakios-kingkong9/build')/('lldb-python-cache-'+str(time.time_ns())))
p=tree/'pexpert/arm/pe_kprintf.c'; text=p.read_text()
old='\t\tPE_kputc = console_write_unbuffered;'
new='''#if defined(BCM2837)
		/* Keep checkpoint diagnostics when no UART or framebuffer is present. */
		PE_kputc = loader_log_putc;
#else
		PE_kputc = console_write_unbuffered;
#endif'''
if new not in text:
    assert text.count(old)==1
    text=text.replace('#include <pexpert/pexpert.h>', '#include <pexpert/pexpert.h>\n#include <pexpert/arm64/board_config.h>')
    p.write_text(text.replace(old,new))
PY
cd "$repo"
kernel/export.sh --to "$repo/build/checkpoint-logging-export" "$tree"
cp "$repo/build/checkpoint-logging-export/patches/0002-platform-arm64.patch" "$repo/kernel/patches/0002-platform-arm64.patch"
cp "$repo/kernel/patches/0002-platform-arm64.patch" "$root/xnu-kernel-mtk-helio/kernel/patches/0002-platform-arm64.patch"
