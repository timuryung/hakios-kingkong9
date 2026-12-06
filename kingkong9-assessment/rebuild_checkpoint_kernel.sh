#!/bin/bash
set -euo pipefail
src='/path/to/kingkong9-workspace'
repo='/home/port-builder/hakios-kingkong9'
cp "$src/xnu-kernel-mtk-helio/kernel/overlay/osfmk/arm64/loader_return.c" "$repo/kernel/overlay/osfmk/arm64/loader_return.c"
cp "$src/xnu-kernel-mtk-helio/kernel/overlay/iokit/Kernel/GenericARMPE.cpp" "$repo/kernel/overlay/iokit/Kernel/GenericARMPE.cpp"
cp "$src/xnu-kernel-mtk-helio/kernel/overlay/iokit/Kernel/MiniIOMobileFramebuffer.cpp" "$repo/kernel/overlay/iokit/Kernel/MiniIOMobileFramebuffer.cpp"
cp "$src/xnu-kernel-mtk-helio/kernel/overlay/osfmk/arm64/gic_v3_irq.c" "$repo/kernel/overlay/osfmk/arm64/gic_v3_irq.c"
for file in mtk_mali.c hakios_input.c mtk_keys.c kingkong9_keys.h kingkong9_keys_protocol.h kingkong9_ft_probe.h kingkong9_ft_i2c.h kingkong9_ft_gpio.h kingkong9_ft_events.h kingkong9_ft_packet.h kingkong9_ft_reset.h; do
    cp "$src/xnu-kernel-mtk-helio/kernel/overlay/bsd/dev/$file" "$repo/kernel/overlay/bsd/dev/$file"
done
cd "$repo"
export THEOS=/home/port-builder/hakios-theos
export XNU_SRC=/home/port-builder/xnu-8796-kingkong9
python3 - <<'PY'
from pathlib import Path
import time,subprocess
tree=Path('/home/port-builder/xnu-8796-kingkong9').resolve()
# When startup.c was exported at the same time as overlay edits, merge both
# into the assembled worktree so assemble.sh can verify an exact tree match.
repo=Path('/home/port-builder/hakios-kingkong9')
for relative in ('osfmk/arm64/loader_return.c','osfmk/arm64/gic_v3_irq.c','iokit/Kernel/GenericARMPE.cpp','iokit/Kernel/MiniIOMobileFramebuffer.cpp',
                 'bsd/dev/mtk_mali.c','bsd/dev/hakios_input.c','bsd/dev/mtk_keys.c','bsd/dev/kingkong9_keys.h','bsd/dev/kingkong9_keys_protocol.h',
                 'bsd/dev/kingkong9_ft_probe.h','bsd/dev/kingkong9_ft_i2c.h','bsd/dev/kingkong9_ft_gpio.h',
                 'bsd/dev/kingkong9_ft_events.h','bsd/dev/kingkong9_ft_packet.h','bsd/dev/kingkong9_ft_reset.h'):
    current=(tree/relative).read_bytes() if (tree/relative).exists() else None
    desired=(repo/'kernel/overlay'/relative).read_bytes()
    result=subprocess.run(['git','-C',str(tree),'show','HEAD:'+relative],capture_output=True)
    committed=result.stdout if result.returncode==0 else None
    assert current in (committed,desired), 'Preserve unexported local edits: '+relative
    (tree/relative).write_bytes(desired)
    (tree/relative).chmod((repo/'kernel/overlay'/relative).stat().st_mode & 0o777)
cache=tree/'tools/lldbmacros/core/__pycache__'
if cache.exists():
    assert cache.resolve().is_relative_to(tree)
    assert all(f.is_file() and f.suffix=='.pyc' for f in cache.iterdir())
    dest=Path('/home/port-builder/hakios-kingkong9/build')/('lldb-python-cache-'+str(time.time_ns()))
    cache.rename(dest)
PY
log="$src/kingkong9-assessment/xnu-bringup/kernel-checkpoint-build.log"
kernel/build.sh -j5 -k BUILD_DSYM=0 > "$log" 2>&1
tail -n 20 "$log"
