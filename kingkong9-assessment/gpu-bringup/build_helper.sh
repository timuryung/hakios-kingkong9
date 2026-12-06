#!/bin/bash
set -euo pipefail
workspace='/path/to/kingkong9-workspace'
repo=/home/port-builder/hakios-kingkong9
out="$workspace/kingkong9-assessment/gpu-bringup/helper"
mkdir -p "$out"
baseline=$(cat "$workspace/kingkong9-assessment/userland-input-recovery/work-directory.txt")
work=$(mktemp -d "$repo/build/kk9-g57-helper.XXXXXX")
printf '%s\n' "$work" > "$out/work-directory.txt"
cp -a "$baseline/root" "$work/root"
python3 - "$workspace" "$baseline" "$work" <<'PY'
import hashlib,json,sys,shutil
from pathlib import Path
w,base,work=map(Path,sys.argv[1:])
p=w/'kingkong9-assessment'
assert hashlib.sha256((base/'root.apfs').read_bytes()).hexdigest()==json.loads((p/'userland-input-recovery/build-verification.json').read_text())['helper_sha256']
gpu=p/'gpu-bringup/mesa-g57'
proof=json.loads((gpu/'clients-build-verification.json').read_text())
for name,folder in (('libOSMesa.8.dylib','lib'),('libhakios-gl.dylib','lib'),('gl_test','bin'),('mali_test','bin')):
    assert hashlib.sha256((gpu/name).read_bytes()).hexdigest()==proof['files'][name]['sha256']
    shutil.copyfile(gpu/name,work/'root'/folder/name)
    (work/'root'/folder/name).chmod(0o755)
rc=work/'root/etc/rc.jobs'
text=rc.read_text()
# The old delayed CPU benchmark is unrelated to graphics and interferes with
# the final minute of this single-CPU measurement.
text=text.replace('/hakios/bin/cpu_test 240 &','')
rc.write_text('/hakios/bin/mali_test\n/hakios/bin/gl_test 0 64 64\n'+text)
PY
python3 "$repo/tools/apfs/mkapfs.py" -z --plain fw -o "$work/root.apfs" "hakios=$work/root"
"$repo/tools/apfs/check-image.sh" "$work/root.apfs" "hakios=$work/root"
python3 - "$baseline" "$work" "$out" <<'PY'
import hashlib,json,sys
from pathlib import Path
base,work,out=map(Path,sys.argv[1:])
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
changes=[]
for old in (base/'root').rglob('*'):
    relative=old.relative_to(base/'root');new=work/'root'/relative
    assert old.is_symlink()==new.is_symlink()
    if old.is_symlink():assert old.readlink()==new.readlink()
    elif old.is_file() and digest(old)!=digest(new):changes.append(relative.as_posix())
assert changes==['etc/rc.jobs'],changes
added=set(p.relative_to(work/'root').as_posix() for p in (work/'root').rglob('*'))-set(p.relative_to(base/'root').as_posix() for p in (base/'root').rglob('*'))
assert added=={'lib/libOSMesa.8.dylib','lib/libhakios-gl.dylib','bin/gl_test','bin/mali_test'}
image=work/'root.apfs';size=image.stat().st_size
assert size%4096==0 and 4<<20<=size<=15<<20
(out/'root-gpu.apfs').write_bytes(image.read_bytes())
result={'helper_sha256':digest(image),'bytes':size,'baseline_sha256':digest(base/'root.apfs'),
        'changed_files':changes,'added_files':sorted(added),'apfs_image_checked':True,'native_execution_verified':False}
(out/'build-verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
PY
