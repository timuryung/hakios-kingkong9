#!/usr/bin/env python3
"""Single entry point for component acquisition, private build and staged install.

Start from unlocked/rooted V33 Android A. Unlocking/rooting and physical
Fastboot entry remain owner actions. --components-only never accesses a phone.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from component_download import cached, digest, fetch_file, need
from fresh_phone import Device, capture_backup, inventory, verify_backup
from install_port import Installer, durable, lock, prepare as prepare_plan
from build_device import build
from builder_context import linux

ROOT = Path(__file__).resolve().parents[1]
COMPONENT_LOCK = ROOT / 'tools/profiles/kingkong9-v33/components.json'


def copy_component(source, destination, expected):
    """Stream across the WSL share without a large DrvFS copy_file_range request."""
    need(not destination.exists(), 'Do not overwrite a component output')
    need(source.stat().st_size == expected['bytes'], 'Source component size mismatch')
    partial = destination.with_name(destination.name + '.part')
    checksum = hashlib.sha256(); remaining = expected['bytes']
    with source.open('rb') as incoming, partial.open('xb') as outgoing:
        while remaining:
            block = incoming.read(min(1 << 20, remaining))
            need(bool(block), 'Truncated component copy')
            outgoing.write(block); checksum.update(block); remaining -= len(block)
        need(not incoming.read(1), 'Source component grew during copy')
        outgoing.flush(); os.fsync(outgoing.fileno())
    need(checksum.hexdigest() == expected['sha256'], 'Copied component hash mismatch')
    partial.replace(destination)


def session(work):
    work = work.expanduser().resolve()
    need(work != ROOT and ROOT not in work.parents, 'Keep the private installer workspace outside the repository')
    marker = work / 'setup-session.json'
    if work.exists():
        need(marker.is_file(), 'Existing directory is not a setup workspace')
        need(json.loads(marker.read_text())['component_lock_sha256'] == digest(COMPONENT_LOCK), 'Component release changed; preserve the old workspace')
    else:
        work.mkdir(parents=True)
        durable(marker, {'schema': 1, 'component_lock_sha256': digest(COMPONENT_LOCK)})
    return work


def components(work, offline=False):
    specification = json.loads(COMPONENT_LOCK.read_text())
    output = work / 'components'
    if (output / 'components.json').exists():
        record = json.loads((output / 'components.json').read_text())
        need(record['component_lock_sha256'] == digest(COMPONENT_LOCK), 'Completed component release mismatch')
        for name, expected in specification['components'].items():
            need(cached(output / name, expected), 'Missing completed component')
        return output
    need(not output.exists(), 'Partial Windows component output: preserve it for diagnosis')
    need(shutil.disk_usage(work).free >= 8 << 30, 'Need at least 8 GiB free on Windows')
    kit = work / 'cache/kingkong9-components-v1.zip'
    print('Checking/downloading the port binary kit...', flush=True)
    fetch_file(specification['kit']['url'], specification['kit'], kit, offline=offline)
    marker = json.loads((work / 'setup-session.json').read_text())
    if 'linux_work' not in marker:
        result = subprocess.run(['wsl.exe', '-d', 'Ubuntu', '--exec', 'python3', '-c',
                                 'from pathlib import Path; print(Path.home()/".cache/hakios-kingkong9")'],
                                check=True, capture_output=True, text=True, timeout=120)
        base = result.stdout.strip()
        need(base.startswith('/') and '\n' not in base, 'Unexpected WSL home directory')
        import hashlib
        marker['linux_work'] = base + '/' + hashlib.sha256(str(work).encode()).hexdigest()[:24]
        durable(work / 'setup-session.json', marker)
    flags = ['--offline'] if offline else []
    subprocess.run(['wsl.exe', '-d', 'Ubuntu', '--exec', 'python3', linux(ROOT / 'tools/component_linux.py'),
                    '--source', linux(ROOT), '--lock', linux(COMPONENT_LOCK), '--kit', linux(kit),
                    '--out', marker['linux_work'], *flags], check=True, timeout=14400)
    # Read through the WSL share in bounded chunks. GNU cp -> DrvFS can exhaust
    # host memory on multi-GiB files even when the reconstruction itself succeeds.
    translated = subprocess.run(['wsl.exe', '-d', 'Ubuntu', '--exec', 'wslpath', '-w',
                                 marker['linux_work'] + '/output'],
                                check=True, capture_output=True, text=True, timeout=120).stdout.strip()
    source = Path(translated)
    need(source.is_absolute(), 'Unexpected WSL output path')
    output.mkdir()
    try:
        for name, expected in specification['components'].items():
            copy_component(source / name, output / name, expected)
        durable(output / 'components.json', {'component_lock_sha256': digest(COMPONENT_LOCK),
                                            'files': specification['components'], 'phone_commands_executed': False})
    except BaseException:
        print('Partial outputs retained; no phone writes were attempted.', file=sys.stderr)
        raise
    return output


def execute(args):
    need(os.name == 'nt', 'Use the Windows entry point with WSL Ubuntu')
    need(__debug__, 'Run without Python -O')
    work = session(args.work)
    with lock(work):
        inputs = components(work, args.offline)
        if args.components_only:
            print('Verified components ready in', inputs); return
        # Resolve prerequisites before capturing or constructing a flash candidate.
        import PIL, unicorn
        need(args.serial or args.backup, 'Specify --serial for a prepared phone or --backup for a host-only build')
        backup = args.backup.resolve() if args.backup else work / 'backup'
        if args.backup or backup.exists():
            verify_backup(backup)
        else:
            device = Device(args.adb, args.serial)
            info = inventory(device)
            backup.mkdir(); capture_backup(device, backup, info)
        plan_path = work / 'plan'
        if not plan_path.exists():
            from argparse import Namespace
            prepare_plan(Namespace(backup=backup, root_apfs=inputs / 'root.apfs', system_apfs=inputs / 'system.apfs', out=plan_path))
        install = Installer(plan_path)
        need(install.backup.resolve() == backup.resolve(), 'Existing plan belongs to a different backup')
        if args.serial:
            need(install.plan['serial'] == args.serial, 'Workspace belongs to another phone')
        need(install.journal['phase'] == 'planned', 'Existing install has started; use INSTALLER.md recovery/stage commands, not setup')
        with lock(plan_path):
            if (plan_path / 'candidate').exists():
                candidate = plan_path / 'candidate'
                report = install.validate_build(candidate)
                attached = json.loads((candidate / 'attachment.json').read_text())
                need(attached['plan_sha256'] == install.token and attached['image_sha256'] == report['image_sha256'] and
                     report['timed_runtime_seconds'] == args.seconds, 'Existing candidate does not match this request')
            else:
                output = build(install, inputs / 'xnu-arm64.experimental.macho', inputs / 'root-controls.apfs',
                               inputs / 'system.apfs', work / 'build', args.seconds)
                install.attach_build(output)
            if not args.install:
                print('Build prepared. No partition writes. Run again with --install to begin the staged trial.'); return
            need(args.serial and not install.plan.get('offline_fixture'), 'A real, explicitly selected phone is required for installation')
            install.device = Device(args.adb, args.serial)
            install.fastboot = args.fastboot; install.boot_serial = args.serial
            print('Ready for the staged install. Enter Fastboot using the phone buttons and boot menu.\n'
                  'The installer will test Android B/A, install shared storage only in verified free space,\n'
                  'and run a timed boot A trial. It saves normal A and never flashes boot B.', flush=True)
            input('Press Enter only when physical Fastboot is showing (Ctrl+C cancels): ')
            install.install()
            print('Timed trial finished and normal Android A was restored.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--serial')
    parser.add_argument('--adb', default='adb'); parser.add_argument('--fastboot', default='fastboot')
    parser.add_argument('--backup', type=Path, help='Existing private capture; allows host-only preparation')
    parser.add_argument('--seconds', type=int, choices=(180, 300, 900), default=300)
    parser.add_argument('--components-only', action='store_true')
    parser.add_argument('--offline', action='store_true', help='Require already cached kit and Apple downloads')
    parser.add_argument('--install', action='store_true', help='Authorize staged writes after physical Fastboot confirmation')
    args = parser.parse_args(argv)
    try:
        need(not (args.components_only and args.install), '--components-only cannot install')
        execute(args); return 0
    except (OSError, ValueError, KeyError, ImportError, AssertionError, subprocess.SubprocessError, KeyboardInterrupt, EOFError) as error:
        print('STOP:', error, file=sys.stderr)
        print('Keep the private workspace. If device stages started, follow INSTALLER.md recovery instructions.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
