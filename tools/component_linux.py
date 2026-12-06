#!/usr/bin/env python3
"""Private Linux component reconstruction. Never opens a phone transport."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath

from component_download import cached, digest, fetch_member, need, read_kit


def run(*args, **kwargs):
    subprocess.run(list(map(str, args)), check=True, timeout=7200, **kwargs)


def safe_name(name):
    path = PurePosixPath(name)
    need(name and not path.is_absolute() and '\\' not in name and
         all(part not in ('', '.', '..') for part in name.split('/')), 'Unsafe component tree path')
    return path


def restore_tree(destination, records, blobs):
    need(not destination.exists(), 'Do not overwrite a helper tree')
    for name in records:
        path = safe_name(name)
        for parent in path.parents:
            if str(parent) != '.':
                need(str(parent) in records and records[str(parent)]['type'] == 'directory', 'Tree parent is not a directory')
    destination.mkdir()
    for name, record in sorted(records.items(), key=lambda item: (item[0].count('/'), item[0])):
        path = destination / safe_name(name)
        kind = record['type']; mode = record['mode']
        need(isinstance(mode, int) and mode & ~0o777 == 0, 'Unexpected tree permissions')
        if kind == 'directory': path.mkdir()
        elif kind == 'symlink':
            need(isinstance(record['target'], str) and '\0' not in record['target'], 'Invalid symlink target')
            path.symlink_to(record['target'])
        elif kind == 'file':
            if record.get('generate'):
                need(record['generate'] == 'apple-launch-job' and
                     re.fullmatch(r'LaunchDaemons/com\.apple\.[A-Za-z0-9_.-]+\.plist', name), 'Unsupported generated tree file')
                continue
            data = blobs[record['sha256']]
            need(len(data) == record['bytes'], 'Tree blob length mismatch')
            path.write_bytes(data)
        else: raise ValueError('Unsupported tree entry type')
        if kind != 'symlink': path.chmod(mode)


def check_tree(tree, records):
    need({p.relative_to(tree).as_posix() for p in tree.rglob('*')} == set(records), 'Unexpected helper tree files')
    for name, record in records.items():
        path = tree / name
        need(stat.S_IMODE(path.lstat().st_mode) == record['mode'], 'Helper mode mismatch: ' + name)
        if record['type'] == 'file':
            need(not path.is_symlink() and path.stat().st_size == record['bytes'] and digest(path) == record['sha256'], 'Helper bytes mismatch: ' + name)
        elif record['type'] == 'symlink':
            need(path.is_symlink() and str(path.readlink()) == record['target'], 'Helper symlink mismatch')
        else: need(path.is_dir() and not path.is_symlink(), 'Helper directory mismatch')


def compose_system(repo, output, stage0):
    """The qualified minimal system recipe, with no optional firmware/bootstrap."""
    root = output / 'sysroot'
    need(not root.exists(), 'Do not overwrite a system work tree')
    shutil.copytree(repo / 'system/rootfs', root, symlinks=True, copy_function=os.link)
    for relative in ('System/Library/LaunchDaemons', 'System/Library/NanoLaunchDaemons',
                     'System/Library/LaunchAngels', 'System/Library/xpc/launchd.plist'):
        path = root / relative
        need(path.parent.resolve().is_relative_to(root.resolve()), 'Redirected system removal parent')
        if path.is_dir() and not path.is_symlink(): shutil.rmtree(path)
        elif path.exists() or path.is_symlink(): path.unlink()
    (root / 'System/Library/LaunchDaemons').symlink_to('/hakios/LaunchDaemons')
    (root / 'hakios').mkdir(exist_ok=True)
    (root / 'System/Volumes/iOS').mkdir(parents=True, exist_ok=True)
    staged = root / 'private/var/staged_system_apps'
    if staged.exists():
        for path in staged.iterdir(): path.rename(root / 'Applications' / path.name)
        shutil.rmtree(root / 'private/var')
    (root / 'sbin/launchd').rename(root / 'sbin/launchd.system')
    (root / 'sbin/launchd').write_bytes(stage0); (root / 'sbin/launchd').chmod(0o755)
    hal = root / 'System/Library/Audio/Plug-Ins/HAL'; hal.mkdir(parents=True, exist_ok=True)
    (hal / 'HakiosAudio.driver').symlink_to('/hakios/lib/HakiosAudio.driver')
    for source, name in (('cryptex', 'OS'), ('cryptex-app', 'App')):
        shutil.copytree(repo / 'system' / source, root / 'System/Cryptexes' / name,
                        symlinks=True, copy_function=os.link, dirs_exist_ok=True)
    cache = root / 'System/Cryptexes/OS/System/Library/Caches/com.apple.dyld'
    cache.mkdir(parents=True, exist_ok=True)
    for path in (repo / 'system/20F66__iPhone10,3_6').glob('dyld_shared_cache_arm64*'):
        if '.symbols' in path.name: continue
        target = cache / path.name
        if target.exists(): target.unlink()
        os.link(path, target)
    return root


def prepare(args):
    need(sys.platform == 'linux' and hasattr(os, 'link'), 'Run the component recipe inside Linux/WSL')
    os.umask(0o022)  # Generated directory modes are part of the pinned APFS bytes.
    out = args.out.resolve(); source = args.source.resolve(); lock_hash = digest(args.lock)
    lock = json.loads(args.lock.read_text())
    need(out != source and source not in out.parents, 'Use a private Linux work directory outside source')
    for command in ('python3', 'cc', 'bash'):
        need(shutil.which(command), 'Missing Linux tool: ' + command)
    seven = shutil.which('7z') or shutil.which('7zz')
    need(seven, 'Install 7-Zip 23 or newer in Ubuntu')
    version = subprocess.check_output([seven, 'i'], text=True)
    match = re.search(r'7-Zip[^\n]*?\b(\d+)\.', version)
    need(match and int(match[1]) >= 23, '7-Zip 23 or newer is required for APFS')
    need(args.kit.stat().st_size == lock['kit']['bytes'] and digest(args.kit) == lock['kit']['sha256'], 'Component kit mismatch')
    manifest, blobs = read_kit(args.kit)
    need(manifest['kernel'] == lock['components']['xnu-arm64.experimental.macho'], 'Kit kernel differs from component profile')
    if out.exists():
        need((out / 'session.json').is_file() and json.loads((out / 'session.json').read_text())['lock_sha256'] == lock_hash, 'Unknown/changed component workspace')
        if (out / 'components.json').exists():
            for name, record in lock['components'].items(): need(cached(out / 'output' / name, record), 'Missing completed component')
            return
        need(not (out / 'assembly-started').exists(), 'Interrupted assembly: preserve this workspace and use a new one; downloads remain reusable')
    else:
        out.mkdir(parents=True)
        (out / 'session.json').write_text(json.dumps({'lock_sha256': lock_hash}))
    need(shutil.disk_usage(out).free >= 24 << 30, 'Need at least 24 GiB free in the Linux filesystem')
    downloads = out / 'downloads'; downloads.mkdir(exist_ok=True)
    for name, record in lock['apple']['files'].items():
        print('Checking/downloading Apple input:', name, flush=True)
        fetch_member(lock['apple'], record, downloads / name, offline=args.offline)
    repo = out / 'source'
    if not repo.exists(): shutil.copytree(source, repo, symlinks=False, ignore=shutil.ignore_patterns('__pycache__', '.git'))
    system = repo / 'xnu-kernel-mtk-helio/system'
    for name in lock['apple']['files']:
        target = system / name
        if not target.exists(): os.link(downloads / name, target)
    # All downloads were hash-verified above; upstream fetch only performs local extraction.
    env = dict(os.environ, KEEP='1')
    run('bash', system / 'fetch.sh', env=env)
    (out / 'assembly-started').write_text('Preserve partial output on failure.\n')
    outputs = out / 'output'; outputs.mkdir()
    build_env = dict(os.environ, HAKIOS_APFS_JOBS='2')
    (outputs / 'xnu-arm64.experimental.macho').write_bytes(blobs[manifest['kernel']['sha256']])
    for name, records in manifest['trees'].items():
        stage = out / name; stage.mkdir()
        restore_tree(stage / 'root', records, blobs)
        labels = [PurePosixPath(path).stem for path, record in records.items() if record.get('generate')]
        job_env = dict(os.environ, OSLOG='com.apple.backboardd'); job_env.pop('TRIM', None)
        run('python3', repo / 'xnu-kernel-mtk-helio/userland/mkjobs.py', system / 'rootfs', stage / 'root/LaunchDaemons', *labels, env=job_env)
        # Generated jobs retain the reference permissions explicitly.
        for path, record in records.items():
            if record.get('generate'): (stage / 'root' / path).chmod(record['mode'])
        check_tree(stage / 'root', records)
        run('python3', repo / 'xnu-kernel-mtk-helio/tools/apfs/mkapfs.py', '-z', '--plain', 'fw', '-o', stage / 'root.apfs', 'hakios=' + str(stage / 'root'), env=build_env)
        shutil.copyfile(stage / 'root.apfs', outputs / ('root.apfs' if name == 'base' else 'root-controls.apfs'))
    stage = out / 'system-build'; stage.mkdir()
    root = compose_system(repo / 'xnu-kernel-mtk-helio', stage, blobs[manifest['stage0']['sha256']])
    run('python3', repo / 'xnu-kernel-mtk-helio/tools/apfs/mkapfs.py', '-z', '-o', outputs / 'system.apfs',
        'System=' + str(root) + ',manifest=' + str(system / 'system.manifest'), env=build_env)
    for name, record in lock['components'].items():
        need(cached(outputs / name, record), 'Missing reconstructed component: ' + name)
    need(digest(args.lock) == lock_hash, 'Component profile changed during assembly; preserve outputs')
    (out / 'components.json').write_text(json.dumps({'lock_sha256': lock_hash, 'files': lock['components'],
        'phone_commands_executed': False, 'apple_files_downloaded_locally': True}, indent=2) + '\n')
    print('All component hashes match the release profile; no phone commands executed.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('out', 'source', 'lock', 'kit'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    try: prepare(args)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print('STOP: ' + str(error), file=sys.stderr); return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
