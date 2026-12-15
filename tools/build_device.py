#!/usr/bin/env python3
"""Build and test a private V33 image from an installer plan. No device I/O.

Windows + WSL Ubuntu/LLVM, Python 3.10+, Pillow and Unicorn are required.
Kernel/helper/system inputs are supplied separately and pinned by SHA-256.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

from install_port import Installer, INPUTS, ROOT, digest_file, durable, lock, need, read_json, sha, verify_bundle
from fresh_phone import new_output

ASSESS = ROOT / 'kingkong9-assessment'
PROFILE = ROOT / 'tools/profiles/kingkong9-v33'
LOADER = ROOT / 'xnu-kernel-mtk-helio/loader'
sys.path[:0] = [str(ASSESS), str(LOADER), str(ROOT / 'xnu-kernel-mtk-helio/tools')]
from bootimg_v4 import parse as boot_parse
from devicetree import parse as fdt_parse
from checkpoint_device_tree import build as build_tree
from builder_context import compile_probe
from dt_identity import hardware_hash
from helper_profiles import qualified as helper_profile, configure as configure_helper

IMAGE_CASES = {'real-xnu-el1-return', 'corrupt-apfs-load-declines-xnu', 'failed-hs-change-declines-xnu',
               'corrupt-system-load-declines-xnu', 'el2-declines-xnu', 'corrupt-return-slot-declines-xnu',
               'zero-timer-declines-xnu', 'unavailable-gic-declines-xnu', 'changed-display-declines-drawing'}


def run_image_suite(out, env):
    """Release Unicorn's multi-GiB mappings at each process boundary."""
    command = [sys.executable, '-E', str(ASSESS / 'test_xnu_checkpoint.py'), '--checkpoint', '54',
               '--revision', 'ufs-system-gpu-v1', '--variant', 'avb']
    discovery = subprocess.run([*command, '--list-cases'], env=env, check=True, capture_output=True, text=True, timeout=90)
    cases = json.loads(discovery.stdout)
    need(isinstance(cases, list) and len(cases) == 9 and set(cases) == IMAGE_CASES, 'Unexpected full-image test coverage')
    image_hash = digest_file(out / 'boot-a-checkpoint.img')
    results = []
    for case in cases:
        target = out / 'emulator-cases/device-builder' / (case + '.json')
        need(not target.exists(), 'Do not reuse stale emulator case results')
        subprocess.run([*command, '--case', case, '--batch-id', 'device-builder'], env=env, check=True, timeout=1800)
        report = read_json(target)
        need(report['image_sha256'] == image_hash and len(report['tests']) == 1 and
             report['tests'][0]['case'] == case and report['tests'][0]['passed'], 'Invalid isolated image test result')
        results.extend(report['tests'])
    need(digest_file(out / 'boot-a-checkpoint.img') == image_hash, 'Image changed during tests')
    durable(out / 'emulator-tests.json', {'image_sha256': image_hash, 'tests': results,
        'actual_hardware_proven': False, 'isolated_case_processes': True})


def fnv(data):
    value = 0xcbf29ce484222325
    for byte in data:
        value = ((value ^ byte) * 0x100000001b3) & 0xffffffffffffffff
    return value


def disjoint(a, n, b, m):
    return a + n <= b or b + m <= a


def memory_map(dtb, nodes, iomem):
    """Retain reserved ranges from both DT mechanisms and the live Linux map."""
    ram = list(struct.iter_unpack('>QQ', nodes['/memory']['reg']))
    reserved = []
    parent = nodes['/reserved-memory']
    need(all(int.from_bytes(parent.get(k, b'\0\0\0\2'), 'big') == 2
             for k in ('#address-cells', '#size-cells')), 'Unsupported reserved-memory cells')
    for name, props in nodes.items():
        if name.startswith('/reserved-memory/') and 'reg' in props:
            reserved.extend((a, n, name) for a, n in struct.iter_unpack('>QQ', props['reg']))
    at = struct.unpack_from('>I', dtb, 16)[0]
    while True:
        need(at + 16 <= len(dtb), 'Truncated FDT reservations')
        a, n = struct.unpack_from('>QQ', dtb, at); at += 16
        if a == n == 0:
            break
        reserved.append((a, n, 'FDT reservation table'))
    system = []; kernel = []
    for line in iomem.splitlines():
        match = re.fullmatch(r'\s*([0-9a-fA-F]+)-([0-9a-fA-F]+) : (.+)', line)
        if not match:
            continue
        a, end = int(match[1], 16), int(match[2], 16) + 1
        need(0 <= a < end <= 1 << 64, 'Invalid iomem range')
        if match[3] == 'System RAM': system.append((a, end - a))
        if match[3] == 'reserved': reserved.append((a, end - a, 'iomem reserved'))
        if match[3] == 'Kernel code': kernel.append(a)
    need(system and len(kernel) == 1 and kernel[0] != 0, 'Capture root-readable /proc/iomem')
    start = int.from_bytes(nodes['/chosen']['linux,initrd-start'], 'big')
    end = int.from_bytes(nodes['/chosen']['linux,initrd-end'], 'big')
    need(0 < start < end, 'Invalid live initrd range')
    return ram, system, reserved, (start, end - start), kernel[0]


def check_window(start, size, memory, *, android_bytes=0):
    ram, system, reserved, initrd, loader = memory
    need(size > 0 and all(any(a <= start and start + size <= a + n for a, n in ranges)
                          for ranges in (ram, system)), 'Build window outside captured System RAM')
    need(disjoint(start, size, *initrd), 'Build window overlaps live initrd')
    for a, n, label in reserved:
        # Linux's own kernel rodata is already part of the exact saved Android Image.
        if label == 'iomem reserved' and start == loader and loader <= a and a + n <= loader + android_bytes:
            continue
        need(disjoint(start, size, a, n), 'Build window overlaps ' + label)


def identity(backup):
    record = read_json(backup / 'backup-manifest.json')['files']
    need('wifi-address.txt' in record, 'Recapture with fresh_phone.py: missing private Wi-Fi identity')
    address = (backup / 'wifi-address.txt').read_text().strip().lower()
    need(re.fullmatch(r'(?:[0-9a-f]{2}:){5}[0-9a-f]{2}', address), 'Invalid captured Wi-Fi address')
    mac = bytes.fromhex(address.replace(':', ''))
    need(not mac[0] & 1 and mac not in (bytes(6), b'\xff' * 6, b'\x02\0\0\0\0\0'), 'Unavailable captured Wi-Fi identity')
    return mac


def target_config(plan, backup, profile):
    cfg = dict(profile['config'])
    cfg['PROBE_UFS_GPT_HASH'] = fnv((backup / 'gpt-primary-header.bin').read_bytes())
    cfg['PROBE_UFS_SYSTEM_LBA'] = plan['gpt_partitions']['super'][0] + (
        plan['bundle_offset'] + (1 << 20) + INPUTS['root.apfs'][0]) // 4096
    cfg['PROBE_UFS_BULK_LBA'] = plan['gpt_partitions']['boot_a'][0] + (48 << 20) // 4096
    for label in ('SYSTEM', 'BULK'):
        start = cfg['PROBE_UFS_' + label + '_LBA']
        need(0 < start < start + cfg['PROBE_UFS_' + label + '_BYTES'] // 4096 <= 1 << 32,
             'Storage addresses exceed READ(10) bounds')
    return cfg


def flatten(kernel, profile, cfg, nodes, mac, seconds, *, metal=False, compositor=False, full_frame=False, refresh_hz=30):
    need(sha(kernel) in (profile['xnu_sha256'], profile.get('public_kernel_sha256')), 'Unqualified XNU kernel')
    # These segment locations and symbols belong to the hash-pinned Mach-O input.
    lo = min(s[1] for s in profile['flat_segments'])
    flat = bytearray(cfg['XNU_FLAT_SIZE'])
    for name, va, memory_size, offset, file_size, protection in profile['flat_segments']:
        need(0 <= va - lo <= va - lo + memory_size <= len(flat) and
             0 <= offset <= offset + file_size <= len(kernel), 'Invalid pinned Mach-O segment')
        flat[va - lo:va - lo + file_size] = kernel[offset:offset + file_size]
    dt, offsets, report = build_tree(nodes, cfg['XNU_PHYS_BASE'], cfg['XNU_MEMORY_SIZE'],
        ramdisk=(cfg['PROBE_UFS_SYSTEM_DEST'], cfg['PROBE_UFS_SYSTEM_BYTES']),
        ramdisk1=(cfg['PROBE_UFS_BULK_DEST'], cfg['PROBE_UFS_BULK_BYTES']),
        display=True, watchdog=True, wifi_mac=mac, keys=True, ft_probe=True, gpu=True)
    at = cfg['XNU_DEVICE_TREE'] - cfg['XNU_FLAT_DEST']
    need(0 <= at and at + len(dt) <= cfg['XNU_BOOT_ARGS'] - cfg['XNU_FLAT_DEST'], 'Apple tree overlaps boot arguments')
    flat[at:at + len(dt)] = dt
    cfg['XNU_DEVICE_TREE_SIZE'] = len(dt)
    cfg['XNU_DT_TIMEBASE'] = cfg['XNU_DEVICE_TREE'] + offsets['/device-tree/cpus/cpu0/timebase-frequency']
    cfg['XNU_DT_FIXED_FREQ'] = cfg['XNU_DEVICE_TREE'] + offsets['/device-tree/cpus/cpu0/fixed-frequency']
    ba = cfg['XNU_BOOT_ARGS'] - cfg['XNU_FLAT_DEST']
    top = (cfg['PROBE_XNU_FB_BACKUP'] + cfg['PROBE_XNU_FB_BYTES'] + 16383) & ~16383
    need(ba >= 0 and ba + 736 <= len(flat) and top <= cfg['XNU_PHYS_BASE'] + cfg['XNU_MEMORY_SIZE'], 'Boot argument range invalid')
    struct.pack_into('<HH', flat, ba, 2, 2)
    struct.pack_into('<QQQQ', flat, ba + 8, cfg['XNU_VIRT_BASE'], cfg['XNU_PHYS_BASE'], cfg['XNU_MEMORY_SIZE'], top)
    struct.pack_into('<Q', flat, ba + 728, cfg['XNU_MEMORY_SIZE'])
    dt_va = cfg['XNU_DEVICE_TREE'] - cfg['XNU_PHYS_BASE'] + cfg['XNU_VIRT_BASE']
    struct.pack_into('<QI', flat, ba + 96, dt_va, len(dt))
    struct.pack_into('<6Q', flat, ba + 40, cfg['PROBE_FB_BASE'] | 1, 1, cfg['PROBE_FB_PITCH'],
                     cfg['PROBE_FB_WIDTH'], cfg['PROBE_XNU_FB_HEIGHT'], 32)
    need(seconds in (180, 300, 900), 'Only 3-, 5- and 15-minute trials are supported')
    need(not compositor or metal, 'Metal compositor requires the Metal driver')
    need(not full_frame or compositor, 'Full-frame redraw requires the Metal compositor')
    need(type(refresh_hz) is int and refresh_hz in (30, 60) and (refresh_hz == 30 or compositor),
         '60 Hz pacing requires the experimental Metal compositor')
    command = (f'cpus=1 debug=0x8 -enable_kprintf_spam serial=0 rd=md0 loader_return_after={seconds}'
               ' kk9_wdt_pet=1 kk9_keys=2 kk9_ft_probe=2 kk9_ft_trace=1'
               f' fb_hz={refresh_hz} fb_threads=1 fb_filter=0 kk9_mali=1 gl=1' + (' metal=1' if metal else '')
               + (' camtl=1' if compositor else '') + (' ca_dirty=0' if full_frame else '')).encode() + b'\0'
    need(len(command) <= 608, 'Boot command too long')
    flat[ba + 108:ba + 108 + len(command)] = command
    return flat, dt, report


def build(install, kernel_path, helper_path, system_path, output, seconds, *, full_frame=False, refresh_hz=30):
    need(__debug__, 'Run without Python -O')
    need(os.name == 'nt', 'This preview requires Windows and WSL Ubuntu; see BUILDER.md')
    import unicorn  # Fail before creating an output if dependencies are missing.
    from checkpoint_font import build as build_font
    print('Validating target backup, component hashes and storage bundle...', flush=True)
    profile = read_json(PROFILE / 'profile.json')
    need(profile.get('hardware_tree_hash_scheme') == 'kk9-static-v2', 'Unsupported hardware fingerprint scheme')
    backup = install.backup
    cfg = target_config(install.plan, backup, profile)
    kernel, helper = kernel_path.read_bytes(), helper_path.read_bytes()
    need(sha(kernel) in (profile['xnu_sha256'], profile.get('public_kernel_sha256')), 'Unqualified XNU kernel')
    helper_spec = helper_profile(sha(helper))
    need(len(helper) == helper_spec['bytes'] and fnv(helper) == helper_spec['fnv64'], 'Helper size/checksum mismatch')
    configure_helper(cfg, helper_spec)
    need(system_path.stat().st_size == INPUTS['system.apfs'][0] and digest_file(system_path) == INPUTS['system.apfs'][1], 'Unqualified system image')
    need(digest_file(install.folder / 'darwin-system.bundle') == install.plan['bundle_sha256'], 'Planned system bundle changed')
    verify_bundle(install.folder / 'darwin-system.bundle', install.plan['bundle_manifest'])
    dtb = (backup / 'hardware.dtb').read_bytes(); nodes = dict(fdt_parse(dtb))
    need(hardware_hash(nodes) == profile['hardware_tree_sha256'], 'Hardware tree differs from the V33 profile')
    memory = memory_map(dtb, nodes, (backup / 'iomem.txt').read_text())
    need(memory[-1] == profile['loader_base'], 'Unsupported Android kernel load address')
    check_window(cfg['XNU_PHYS_BASE'], cfg['XNU_MEMORY_SIZE'], memory)
    check_window(cfg['PROBE_UFS_OLD_RAM_START'], cfg['PROBE_UFS_OLD_RAM_END'] - cfg['PROBE_UFS_OLD_RAM_START'], memory)
    # The loader checks the display registers again at boot and declines changed modes.
    framebuffer = [props for props in nodes.values() if props.get('compatible') == b'mediatek,framebuffer\0']
    need(len(framebuffer) == 1, 'Missing unique framebuffer reservation')
    fb_start, fb_size = struct.unpack('>QQ', framebuffer[0]['reg'])
    need(fb_start <= cfg['PROBE_FB_BASE'] and cfg['PROBE_FB_BASE'] + cfg['PROBE_XNU_FB_BYTES'] <= fb_start + fb_size,
         'Profile framebuffer outside captured reservation')
    need(any(a <= cfg['PROBE_CONSOLE'] and cfg['PROBE_CONSOLE'] + cfg['PROBE_CONSOLE_SIZE'] <= a + n
             for name, props in nodes.items() if name.startswith('/reserved-memory/') and
             props.get('compatible') == b'mediatek,pstore\0'
             for a, n in struct.iter_unpack('>QQ', props.get('reg', b''))), 'Console outside captured pstore reservation')
    mac = identity(backup)
    flat, dt, dt_report = flatten(kernel, profile, cfg, nodes, mac, seconds,
        metal=helper_spec['mode'] != 'opengl', compositor=helper_spec['mode'] == 'metal-compositor',
        full_frame=full_frame, refresh_hz=refresh_hz)
    out = new_output(output)
    need(shutil.disk_usage(out).free > 1 << 30, 'Need at least 1 GiB free for builds and tests')
    source = out / 'loader-source'; source.mkdir()
    names = ['xnu_probe.c', 'xnu_probe_start.S', 'entry_probe_chain.S', 'link.ld', 'checkpoint_console.h', 'checkpoint_graphics_log.h',
             'ufs_cold_readonly.h', 'kingkong9_gpu_jobs.h', 'kingkong9_gpu_power.h', 'kingkong9_gpu_pmic.h']
    source_hashes = {}
    for name in names:
        data = (LOADER / name).read_bytes(); (source / name).write_bytes(data); source_hashes[name] = sha(data)
    for name, key in [('ufs_cold_readonly.h', 'ufs_driver_source_sha256'), ('kingkong9_gpu_jobs.h', 'gpu_jobs_source_sha256'),
                      ('kingkong9_gpu_power.h', 'gpu_power_source_sha256'), ('kingkong9_gpu_pmic.h', 'gpu_pmic_source_sha256')]:
        need(source_hashes[name] == profile[key], 'Driver source changed; qualify a new profile: ' + name)
        shutil.copyfile(source / name, out / name)
    build_font(out)
    (out / 'checkpoint_config.h').write_text(''.join(f'#define {key} {value:#x}ULL\n' for key, value in cfg.items()), newline='\n')
    print('Compiling the target loader and packaging saved Android A...', flush=True)
    compile_probe(source, out, profile['loader_base'])
    symbols = {line.split()[-1]: int(line.split()[0], 16) for line in (out / 'loader-symbols.txt').read_text().splitlines() if len(line.split()) == 3}
    need(symbols['__loader_end'] <= cfg['PROBE_UFS_AREA'] - 4096, 'Loader overlaps UFS DMA guard')
    chain = (out / 'chain.bin').read_bytes(); need(len(chain) <= 64, 'Chain stub exceeds its slot')
    payload = chain + bytes(64 - len(chain)) + flat
    (out / 'payload.bin').write_bytes(payload); (out / 'xnu-flat.bin').write_bytes(flat)
    (out / 'apple-device-tree.bin').write_bytes(dt); durable(out / 'apple-device-tree.json', dt_report)
    (out / 'carrier-root.apfs').write_bytes(helper)
    target = out / 'boot-a-checkpoint.img'
    subprocess.run([sys.executable, '-E', str(LOADER / 'chainboot.py'), str(install.folder / 'android-a.img'),
                    str(out / 'probe.bin'), str(target), str(out / 'payload.bin'),
                    '--partition-size', str(64 << 20), '--allow-unsigned'], check=True, timeout=180)
    packed = target.read_bytes(); need(len(packed) < 48 << 20, 'Boot image overlaps helper carrier')
    target.write_bytes(packed + bytes((48 << 20) - len(packed)) + helper)
    avb = ROOT / 'tools/vendor/avbtool.py'
    subprocess.run([sys.executable, '-E', str(avb), 'add_hash_footer', '--image', str(target), '--partition_size', str(64 << 20),
                    '--partition_name', 'boot', '--algorithm', 'NONE', '--hash_algorithm', 'sha256', '--salt', '00' * 32,
                    '--prop', 'com.android.build.boot.os_version:12', '--prop', 'com.android.build.boot.security_patch:2024-04-05'],
                   check=True, timeout=180)
    shutil.copyfile(target, out / 'boot.img')
    verified = subprocess.run([sys.executable, '-E', str(avb), 'verify_image', '--image', str(out / 'boot.img')],
                              check=True, capture_output=True, timeout=90)
    (out / 'avb-verification.txt').write_bytes(verified.stdout + verified.stderr)
    image = target.read_bytes(); parts = boot_parse(image); normal = boot_parse((install.folder / 'android-a.img').read_bytes())
    blob = gzip.decompress(parts['kernel']); android = gzip.decompress(normal['kernel'])
    original_length, payload_offset = struct.unpack_from('<QQ', blob, 40)
    span = struct.unpack_from('<Q', blob, 16)[0]
    need(parts['ramdisk'] == normal['ramdisk'] and original_length == len(android) and
         blob[0x40000:0x40000 + len(android)] == android, 'Android return payload changed')
    need(blob[payload_offset:] == payload and len(blob) <= span and len(image) == 64 << 20, 'Packed payload mismatch')
    check_window(profile['loader_base'], span, memory, android_bytes=len(android))
    need(disjoint(profile['loader_base'], span, cfg['XNU_PHYS_BASE'], cfg['XNU_MEMORY_SIZE']) and
         disjoint(profile['loader_base'], span, cfg['PROBE_UFS_OLD_RAM_START'], cfg['PROBE_UFS_OLD_RAM_END'] - cfg['PROBE_UFS_OLD_RAM_START']), 'Loader overlaps reserved work windows')
    (out / 'uncompressed.bin').write_bytes(blob)
    report = dict(checkpoint=54, config=cfg, image_sha256=sha(image), image_bytes=len(image),
        xnu_sha256=sha(kernel), kernel_symbols=profile['kernel_symbols'], flat_segments=profile['flat_segments'],
        loader_base=profile['loader_base'], loaded_reservation_bytes=span, payload_offset=payload_offset,
        required_super_sha256=install.plan['prefixes']['installed'], carrier_sha256=sha(helper), graphics_mode=helper_spec['mode'],
        redraw_mode='full-frame' if full_frame else 'partial',
        ufs_driver_source_sha256=source_hashes['ufs_cold_readonly.h'], ramdisk_preserved=True, android_kernel_preserved=True,
        memory_ranges_checked=True, ufs_apfs_root=True, ufs_system_root=True, ufs_cold_gpt_read=True,
        gpu_power_cycle=True, gpu_xnu=True, gpu_render_requested=True, native_buttons_mode=2,
        native_ft_touch=True, native_ft_id_probe=True, native_ft_reset_release=True, native_ft_calibration=True,
        xnu_framebuffer=True, temporary_framebuffer_console=True, timed_runtime_seconds=seconds,
        full_partition_image_with_consistent_unsigned_avb=True, device_boot_tested=False,
        device_commands_executed=False, plan_sha256=install.token, loader_source_sha256=source_hashes,
        profile_sha256=digest_file(PROFILE / 'profile.json'), offline_fixture=bool(install.plan.get('offline_fixture')),
        software_display_budget={'target_hz': refresh_hz, 'threads': 1, 'bilinear_filter': False, 'panel_register_changes': False})
    durable(out / 'build-verification.json', report)
    durable(out / 'identity-provenance.json', {'device_serial': install.plan['serial'], 'wifi_mac': mac.hex(':'),
        'source': 'Target backup: Android /sys/class/net/wlan0/address', 'backup_manifest_sha256': digest_file(backup / 'backup-manifest.json')})
    context = {'output': str(out), 'kernel': str(kernel_path), 'system': str(system_path),
               'gpt_prefix': str(backup / 'gpt-prefix.bin'), 'fixtures': str(PROFILE), 'image_sha256': sha(image)}
    durable(out / 'test-context.json', context)
    env = dict(os.environ, KK9_BUILD_CONTEXT=str(out / 'test-context.json'))
    for script in ('test_ufs_cold.py', 'test_full_system_boundaries.py'):
        print('Running fresh image suite:', script, flush=True)
        subprocess.run([sys.executable, '-E', str(ASSESS / script), '--checkpoint', '54', '--revision', 'ufs-system-gpu-v1'],
                       env=env, check=True, timeout=3600)
    print('Running nine isolated packaged-loader/XNU cases...', flush=True)
    run_image_suite(out, env)
    shutil.copyfile(out / 'ufs-tests/results.json', out / 'ufs-tests.json')
    install.validate_build(out)
    durable(out / 'builder-result.json', {'image_sha256': sha(image), 'plan_sha256': install.token,
        'fresh_image_tests_passed': True, 'device_commands_executed': False, 'fresh_device_boot_tested': False,
        'scope': 'Host/emulator validation only; physical fresh-phone qualification is outstanding.'})
    print('Built and tested a private target image. No phone commands issued.', flush=True)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--helper', type=Path, required=True)
    parser.add_argument('--system-apfs', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--seconds', type=int, choices=(180, 300, 900), default=300)
    parser.add_argument('--full-frame', action='store_true', help='Experimental Metal compositor: redraw whole frames')
    parser.add_argument('--refresh-hz', type=int, choices=(30, 60), default=30,
                        help='Frame pacing target; 60 is experimental and requires the Metal compositor')
    parser.add_argument('--attach', action='store_true', help='Attach only after all fresh suites pass; no flashing')
    args = parser.parse_args(argv)
    try:
        with lock(args.work):
            install = Installer(args.work.resolve())
            need(install.journal['phase'] in ('planned', 'fallback-verified', 'installed-verified'), 'Finish interrupted installation/recovery first')
            need(not args.attach or not (install.folder / 'candidate').exists(), 'A candidate is already attached')
            out = build(install, args.kernel.resolve(), args.helper.resolve(), args.system_apfs.resolve(), args.out, args.seconds,
                        full_frame=args.full_frame, refresh_hz=args.refresh_hz)
            if args.attach: install.attach_build(out)
        return 0
    except (ValueError, OSError, KeyError, TypeError, AssertionError, ImportError, struct.error, subprocess.SubprocessError) as exc:
        print('STOP:', exc, file=sys.stderr)
        print('Preserve partial output for diagnosis. No device command was executed.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
