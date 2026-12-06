#!/bin/bash
# Offline, isolated compiler/library build. No phone commands or image writes.
set -euo pipefail
repo=/home/port-builder/hakios-kingkong9
workspace='/path/to/kingkong9-workspace'
out="$workspace/kingkong9-assessment/gpu-bringup/mesa-g57"
mkdir -p "$out"
stage=$(mktemp -d "$repo/build/kk9-mesa-g57.XXXXXX")
printf '%s\n' "$stage" > "$out/work-directory.txt"
mkdir -p "$stage/tools" "$stage/kernel/deps"
cp -a "$workspace/xnu-kernel-mtk-helio/tools/mesa" "$stage/tools/"
cp "$workspace/xnu-kernel-mtk-helio/tools/mk-mesa.sh" "$stage/tools/"
cp "$repo/kernel/env.sh" "$repo/kernel/UPSTREAM" "$stage/kernel/"
for item in host hostinc sdk; do ln -s "$repo/kernel/deps/$item" "$stage/kernel/deps/$item"; done
python3 - "$stage/tools/mk-mesa.sh" "$workspace" <<'PY'
import sys
from pathlib import Path
p=Path(sys.argv[1]);s=p.read_text()
old='# ours, kept in the repository: always the current ones'
assert s.count(old)==1
s=s.replace(old,'python3 "'+sys.argv[2]+'/kingkong9-assessment/gpu-bringup/enable_g57_mesa.py" "$B/mesa-$VERSION"\n'+old)
# Bound build memory use. Preserve the source script and installed build trees.
s=s.replace('ninja -C $BUILD', 'ninja -j5 -C $BUILD')
p.write_text(s)
PY
export THEOS=/home/port-builder/hakios-theos
export DRIVERS=softpipe,panfrost
export AIR=1
bash "$stage/tools/mk-mesa.sh" > "$out/build.log" 2>&1
cp "$stage/kernel/deps/build/mesa/g57-architecture.patch" "$out/"
cp "$stage/kernel/deps/build/mesa/out/libOSMesa.8.dylib" "$stage/kernel/deps/build/mesa/out/air_run" "$out/"
python3 - "$stage" "$out" <<'PY'
import hashlib,json,sys
from pathlib import Path
stage,out=map(Path,sys.argv[1:])
files={p.name:{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in out.iterdir() if p.name in ('libOSMesa.8.dylib','air_run','g57-architecture.patch')}
result={'scope':'Offline Darwin arm64 Mesa with v7 and v9; NOT installed, no GPU execution proof', 'mesa_version':'25.0.7','stage':str(stage),'files':files,'hardware_acceleration_verified':False}
(out/'build-verification.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
PY
