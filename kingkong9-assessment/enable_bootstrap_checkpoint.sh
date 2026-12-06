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
p=tree/'osfmk/kern/startup.c'; text=p.read_text()
# ID 30 is already used in arm_init.c; retire the unflashed duplicate.
retired='\n#if defined(__arm64__)\n\textern void loader_checkpoint(uint64_t n);\n\tloader_checkpoint(30);\n#endif'
text=text.replace(retired,'')
old='\tvm_mem_bootstrap();'
new=old+'''
#if defined(__arm64__)
	/* Bounded board bring-up: return after Mach's VM bootstrap, before scheduling. */
	extern void loader_checkpoint(uint64_t n);
	loader_checkpoint(22);
#endif'''
if new not in text:
    assert text.count(old)==1
    text=text.replace(old,new)
for call,checkpoint in [('\tsched_init();',23),('\tthread_deallocate(thread);',24),
                        ('\tthread_daemon_init();',25),('\tPE_init_iokit();',26),
                        ('\tkernel_startup_initialize_upto(STARTUP_SUB_EARLY_BOOT);',50),
                        ('\tvm_set_restrictions(machine_info.max_cpus);',51)]:
    block=call+f'''
#if defined(__arm64__)
	extern void loader_checkpoint(uint64_t n);
	loader_checkpoint({checkpoint});
#endif'''
    if checkpoint==50:
        block=block.replace('\tloader_checkpoint(50);', '\textern void loader_log_line(const char *line);\n\tloader_log_line("Early boot services initialized\\n");\n\tloader_checkpoint(50);')
    if checkpoint==51:
        block=block.replace('\tloader_checkpoint(51);', '\textern void loader_log_line(const char *line);\n\tloader_log_line("Kernel lockdown and CPU restrictions completed\\n");\n\tloader_checkpoint(51);')
    if block not in text:
        assert text.count(call)==1, call
        text=text.replace(call,block)
p.write_text(text)
p=tree/'bsd/kern/bsd_init.c'; text=p.read_text()
call='\tinit_rootvnode = NULLVP;  /* use rootvnode after this point */'
block=call+'\n#if defined(__arm64__)\n\textern void loader_checkpoint(uint64_t n);\n\textern void loader_log_line(const char *line);\n\tloader_log_line("BSD root filesystem mounted and root vnode installed\\n");\n\tloader_checkpoint(52);\n#endif'
if block not in text:
    assert text.count(call)==1
    text=text.replace(call,block)
p.write_text(text)
p=tree/'bsd/kern/kern_prot.c'; text=p.read_text()
call='getpid(proc_t p, __unused struct getpid_args *uap, int32_t *retval)\n{\n\t*retval = proc_getpid(p);'
block=call+'\n#if defined(__arm64__)\n\textern void loader_checkpoint(uint64_t n);\n\tif (*retval == 1) loader_checkpoint(53);\n#endif'
if block not in text:
    assert text.count(call)==1
    text=text.replace(call,block)
p.write_text(text)
PY
cd "$repo"
kernel/export.sh --to "$repo/build/checkpoint-bootstrap-export" "$tree"
cp "$repo/build/checkpoint-bootstrap-export/patches/0004-mach.patch" "$repo/kernel/patches/0004-mach.patch"
cp "$repo/kernel/patches/0004-mach.patch" "$root/xnu-kernel-mtk-helio/kernel/patches/0004-mach.patch"
cp "$repo/build/checkpoint-bootstrap-export/patches/0006-bsd-process.patch" "$repo/kernel/patches/0006-bsd-process.patch"
cp "$repo/kernel/patches/0006-bsd-process.patch" "$root/xnu-kernel-mtk-helio/kernel/patches/0006-bsd-process.patch"
