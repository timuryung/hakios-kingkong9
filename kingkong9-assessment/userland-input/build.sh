#!/bin/bash
set -euo pipefail
repo=/home/port-builder/hakios-kingkong9
workspace='/path/to/kingkong9-workspace'
out="$workspace/kingkong9-assessment/userland-input-recovery"
mkdir -p "$out"
baseline=/home/port-builder/hakios-kingkong9/build/kk9-lsd-diagnostics.GEkFvI
export THEOS=/home/port-builder/hakios-theos
source "$repo/kernel/env.sh"
work=$(mktemp -d "$repo/build/kk9-input-batch.XXXXXX")
printf '%s\n' "$work" > "$out/work-directory.txt"
python3 - "$baseline" <<'PY'
import hashlib,sys
from pathlib import Path
p=Path(sys.argv[1])
assert hashlib.sha256((p/'root.apfs').read_bytes()).hexdigest()=='3cfe6c50db41ea94061bdd162c960aa58bbfe9e50d5a695d4bad9a8444e64031'
assert hashlib.sha256((p/'root/lib/libhakios.dylib').read_bytes()).hexdigest()=='3e1af1dd088d4f9f5689f05362e567fbe0a775baefe7ee6739a5aa53a083544d'
PY
cp -a "$baseline/root" "$work/root"
xnu-clang -arch arm64 -isysroot "$THEOS/sdks/iPhoneOS16.5.sdk" -O1 -dynamiclib \
    -install_name /hakios/lib/libhakios.dylib -framework CoreFoundation -framework IOKit -lobjc \
    -o "$work/root/lib/libhakios.dylib" "$workspace/xnu-kernel-mtk-helio/userland/src/inject.c"
python3 "$repo/tools/apfs/mkapfs.py" -z --plain fw -o "$work/root.apfs" "hakios=$work/root"
"$repo/tools/apfs/check-image.sh" "$work/root.apfs" "hakios=$work/root"
python3 - "$baseline" "$work" "$workspace" "$out" <<'PY'
import hashlib,json,sys
from pathlib import Path
base,work,workspace,out=map(Path,sys.argv[1:])
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
changed=[]
for old in (base/'root').rglob('*'):
    relative=old.relative_to(base/'root');new=work/'root'/relative
    assert old.is_symlink()==new.is_symlink()
    if old.is_symlink():assert old.readlink()==new.readlink()
    elif old.is_file() and digest(old)!=digest(new):changed.append(relative.as_posix())
assert changed==['lib/libhakios.dylib'],changed
assert set(p.relative_to(base/'root') for p in (base/'root').rglob('*'))==set(p.relative_to(work/'root') for p in (work/'root').rglob('*'))
assert (work/'root.apfs').stat().st_size==4<<20
(out/'root-input.apfs').write_bytes((work/'root.apfs').read_bytes())
result={'scope':'Offline helper build only; native execution untested','baseline_helper_sha256':digest(base/'root.apfs'),
 'helper_sha256':digest(work/'root.apfs'),'changed_files':changed,'library_sha256':digest(work/'root/lib/libhakios.dylib'),
 'source_sha256':digest(workspace/'xnu-kernel-mtk-helio/userland/src/inject.c'),
 'coalescing_header_sha256':digest(workspace/'xnu-kernel-mtk-helio/userland/src/kk9_input_batch.h'),
 'source_tree_checked':True,'apfs_image_checked':True}
(out/'build-verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
PY
