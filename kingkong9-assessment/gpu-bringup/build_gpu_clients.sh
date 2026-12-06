#!/bin/bash
# Build diagnostics and the CoreAnimation GL bridge against the isolated G57 library.
# No packaging, installation, GPU MMIO, or phone commands.
set -euo pipefail
workspace='/path/to/kingkong9-workspace'
repo=/home/port-builder/hakios-kingkong9
out="$workspace/kingkong9-assessment/gpu-bringup/mesa-g57"
stage=$(cat "$out/work-directory.txt")
mesa="$stage/kernel/deps/build/mesa/out"
test -f "$out/build-verification.json"
test -f "$mesa/libOSMesa.8.dylib"
export THEOS=/home/port-builder/hakios-theos
source "$repo/kernel/env.sh"
src="$workspace/xnu-kernel-mtk-helio/userland/src"
obj="$stage/gpu-clients"
mkdir -p "$obj"
python3 "$workspace/xnu-kernel-mtk-helio/userland/mkeagl.py" \
    "$src/eagl_slots.txt" "$mesa/gl.xml" "$mesa/exported-gl.txt" "$src/eagl.c" > "$obj/eagl_gen.h"
cc=(xnu-clang -arch arm64 -isysroot "$THEOS/sdks/iPhoneOS16.5.sdk" -O1)
"${cc[@]}" -dynamiclib -install_name /hakios/lib/libhakios-gl.dylib -I"$obj" \
    -framework CoreFoundation -framework IOKit -framework IOSurface -lobjc \
    "$mesa/libOSMesa.8.dylib" -o "$obj/libhakios-gl.dylib" "$src/eagl.c" "$src/gl_osmesa.c"
"${cc[@]}" -framework CoreFoundation -framework IOKit "$mesa/libOSMesa.8.dylib" \
    -o "$obj/gl_test" "$src/gl_test.c"
"${cc[@]}" -framework CoreFoundation -framework IOKit -o "$obj/mali_test" "$src/mali_test.c"
cp "$obj/libhakios-gl.dylib" "$obj/gl_test" "$obj/mali_test" "$out/"
python3 - "$out" "$src" <<'PY'
import hashlib,json,struct,sys
from pathlib import Path
out,src=map(Path,sys.argv[1:])
files={}
for name,kind in (('libOSMesa.8.dylib',6),('libhakios-gl.dylib',6),('gl_test',2),('mali_test',2),('air_run',2)):
    data=(out/name).read_bytes()
    magic,cpu,subtype,filetype=struct.unpack_from('<4I',data)
    assert (magic,cpu,filetype)==(0xfeedfacf,0x100000c,kind),(name,magic,cpu,filetype)
    files[name]={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'mach_o':'arm64','file_type':kind}
result={'scope':'Offline arm64 build and Mach-O header validation only; GPU execution and UI acceleration untested',
        'files':files,'source_sha256':{name:hashlib.sha256((src/name).read_bytes()).hexdigest() for name in ('eagl.c','gl_osmesa.c','gl_test.c','mali_test.c')}}
(out/'clients-build-verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
PY
