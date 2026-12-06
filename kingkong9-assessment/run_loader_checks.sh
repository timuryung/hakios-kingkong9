#!/bin/bash
set -euo pipefail
src='/path/to/kingkong9-workspace/xnu-kernel-mtk-helio'
check='/home/port-builder/hakios-hostcheck.1d38zS'
log='/path/to/kingkong9-workspace/kingkong9-assessment/logs/loader-port-checks.log'
for target in /home/port-builder/hakios-kingkong9 "$check"; do
  for file in loader/start.S loader/fbdiag_start.S loader/entry_probe.S loader/entry_probe_chain.S loader/xnu_probe_start.S loader/xnu_probe.c loader/link.ld loader/build.sh loader/build_fbdiag.sh tools/boards.py tests/loader_layout_test.py tests/tools_test.py tests/run.sh devices/_template/board.toml docs/kingkong9-preparation.md; do
    cp "$src/$file" "$target/$file"
  done
  for file in kernel/overlay/osfmk/arm64/loader_return.c kernel/overlay/osfmk/arm64/gic_v3_irq.c kernel/overlay/iokit/Kernel/GenericARMPE.cpp kernel/patches/0002-platform-arm64.patch kernel/patches/0004-mach.patch; do
    cp "$src/$file" "$target/$file"
  done
done
cd "$check"
git init -q
git add -A
if make check > "$log" 2>&1; then
  tail -n 12 "$log"
else
  tail -n 65 "$log"
  exit 1
fi
cp tests/soc/mt0001.toml soc/mt0001.toml
mkdir -p devices/phone-a
cp tests/devices/phone-a/board.toml devices/phone-a/board.toml
HAKIOS_BOARD=phone-a loader/build.sh >> "$log" 2>&1
python3 - <<'PY'
from pathlib import Path
p = Path('devices/phone-a/board.toml')
p.write_text(p.read_text().replace('kernel_load = 0x41080000', 'kernel_load = 0x40000000\ntext_offset = 0'))
PY
HAKIOS_BOARD=phone-a loader/build.sh >> "$log" 2>&1
python3 - <<'PY'
from pathlib import Path
import struct
b = Path('build/loader/mtkloader.bin').read_bytes()
assert b[56:60] == b'ARM\x64'
assert struct.unpack_from('<Q', b, 8)[0] == 0
print('Build script integration: zero-offset stand-in loader header verified; not a phone image.')
PY
tail -n 12 "$log"
