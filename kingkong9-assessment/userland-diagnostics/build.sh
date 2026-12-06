#!/bin/bash
set -euo pipefail
repo=/home/port-builder/hakios-kingkong9
out='/path/to/kingkong9-workspace/kingkong9-assessment/userland-diagnostics'
export THEOS=/home/port-builder/hakios-theos
source "$repo/kernel/env.sh"
work=$(mktemp -d "$repo/build/kk9-lsd-diagnostics.XXXXXX")
printf '%s\n' "$work" > "$out/work-directory.txt"
cp -a "$repo/userland/root" "$work/root"
python3 - "$repo" "$work" <<'PY'
from pathlib import Path
import hashlib,sys
repo,work=map(Path,sys.argv[1:])
source=(repo/'userland/src/inject_sb.c').read_bytes()
assert hashlib.sha256(source).hexdigest()=='0f2cd20c9ea05a628e7e85913ecca49df770a6d4f75d7b38a62586478d7634a7'
old=b'hang_frame(unsigned i, uintptr_t address)\n{\n'
assert source.count(old)==1
new=old+b'\tuintptr_t raw = address & 0x0000000fffffffffULL;\n\tkeep_line("sb address #%u %#lx (unslid)", i, (unsigned long)(raw >= CACHE_BASE + slide ? raw - slide : raw));\n'
(work/'inject_sb_trace.c').write_bytes(source.replace(old,new))
PY
xnu-clang -arch arm64 -isysroot "$THEOS/sdks/iPhoneOS16.5.sdk" -O1 -dynamiclib \
    -install_name /hakios/lib/libhakios-sb.dylib -framework CoreFoundation -framework IOKit -lobjc \
    -o "$work/root/lib/libhakios-sb.dylib" "$work/inject_sb_trace.c"
xnu-clang -arch arm64 -isysroot "$THEOS/sdks/iPhoneOS16.5.sdk" -O1 -Wall -Wextra -Werror -dynamiclib \
    -install_name /hakios/lib/libkk9-lsd-trace.dylib -o "$work/root/lib/libkk9-lsd-trace.dylib" "$out/lsd_trace.c"
printf '\n/hakios/lib/libkk9-lsd-trace.dylib lsd\n' >> "$work/root/etc/inject.conf"
python3 "$repo/tools/apfs/mkapfs.py" -z --plain fw -o "$work/root.apfs" "hakios=$work/root"
"$repo/tools/apfs/check-image.sh" "$work/root.apfs" "hakios=$work/root"
cp "$work/root.apfs" "$out/root-diagnostics.apfs"
cp "$work/inject_sb_trace.c" "$out/inject_sb_trace.c"
sha256sum "$out/root-diagnostics.apfs"
