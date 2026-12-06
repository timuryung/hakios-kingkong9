#!/bin/bash
set -euo pipefail
workspace='/path/to/kingkong9-workspace'
repo=/home/port-builder/hakios-kingkong9
out="$workspace/kingkong9-assessment/userland-controls"
baseline=/home/port-builder/hakios-kingkong9/build/kk9-g57-helper.yOwc6R
work=$(mktemp -d "$repo/build/kk9-controls.XXXXXX")
printf '%s\n' "$work" > "$out/work-directory.txt"
python3 - "$baseline" <<'PY'
import hashlib,sys
from pathlib import Path
assert hashlib.sha256((Path(sys.argv[1])/'root.apfs').read_bytes()).hexdigest()=='8e56d1bbb7b6dd33afbc02be6ae5167f7de120dfece100f9b74452bde8924bc2'
PY
cp -a "$baseline/root" "$work/root"
env -u TRIM OSLOG='' python3 "$workspace/xnu-kernel-mtk-helio/userland/mkjobs.py" "$repo/system/rootfs" "$work/root/LaunchDaemons" com.apple.mediaserverd
python3 "$repo/tools/apfs/mkapfs.py" -z --plain fw -o "$work/root.apfs" "hakios=$work/root"
"$repo/tools/apfs/check-image.sh" "$work/root.apfs" "hakios=$work/root"
python3 - "$baseline" "$work" "$out" "$repo" <<'PY'
import hashlib,json,plistlib,sys
from pathlib import Path
base,work,out,repo=map(Path,sys.argv[1:])
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for old in (base/'root').rglob('*'):
    new=work/'root'/old.relative_to(base/'root')
    assert old.is_symlink()==new.is_symlink()
    if old.is_symlink():assert old.readlink()==new.readlink()
    elif old.is_file():assert digest(old)==digest(new),str(old)
added=set(p.relative_to(work/'root').as_posix() for p in (work/'root').rglob('*'))-set(p.relative_to(base/'root').as_posix() for p in (base/'root').rglob('*'))
assert added=={'LaunchDaemons/com.apple.mediaserverd.plist'},added
job=plistlib.loads((work/'root/LaunchDaemons/com.apple.mediaserverd.plist').read_bytes())
assert 'com.apple.audio.AudioSession' in job['MachServices']
assert (repo/'system/rootfs'/job['ProgramArguments'][0].lstrip('/')).is_file()
image=work/'root.apfs'
assert image.stat().st_size<=15<<20
(out/'root-controls.apfs').write_bytes(image.read_bytes())
result={'helper_sha256':digest(image),'bytes':image.stat().st_size,'baseline_sha256':digest(base/'root.apfs'),
 'changed_files':[],'added_files':sorted(added),'apfs_image_checked':True,'native_execution_verified':False,
 'purpose':'Start existing iOS audio server for system volume control; no speaker hardware driver enabled',
 'mediaserverd_program_sha256':digest(repo/'system/rootfs'/job['ProgramArguments'][0].lstrip('/'))}
(out/'build-verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
PY
