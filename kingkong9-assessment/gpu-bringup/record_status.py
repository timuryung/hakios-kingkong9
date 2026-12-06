"""Summarize measured GPU facts without equating compilation with acceleration."""
import hashlib, json, re
from pathlib import Path

P = Path(__file__).resolve().parent
e = P.parent / 'xnu-bringup/checkpoint-20-avb-gpu-state-v1'
state = json.loads((e / 'device-test-state.json').read_text())
snapshot = json.loads((e / 'gpu-power-snapshot.json').read_text())
build = json.loads((e / 'build-verification.json').read_text())
assert state['image_sha256'] == snapshot['image_sha256'] == build['image_sha256']
assert snapshot['complete'] and snapshot['read_only']
assert all(state[k] for k in ('normal_rooted_a_restored', 'boot_b_stock_hash_verified', 'shared_super_unchanged'))
regs = {(r['base'], r['offset']): r['value'] for r in snapshot['registers']}
assert len(regs) == 16
domains = []
for index in range(4):
    control = regs[0x10006000, 0x308 + index * 4]
    bit = 1 << (index + 2)
    status = bool(regs[0x10006000, 0x16c] & bit)
    status2 = bool(regs[0x10006000, 0x170] & bit)
    domains.append({'name': 'MFG' + str(index), 'control': hex(control),
                    'power_status': status, 'power_status_secondary': status2,
                    'power_on_requested': bool(control & 0xc),
                    'clock_disabled': bool(control & 0x10),
                    'isolated': bool(control & 2), 'sram_power_down_acknowledged': bool(control & 0x1000)})
pll = regs[0x1000c000, 0x26c]
programmed_mhz = ((pll & 0x3fffff) * 26 / 16384) / (1 << ((pll >> 24) & 7))
mesa_path = P / 'mesa-g57/build-verification.json'
mesa = json.loads(mesa_path.read_text()) if mesa_path.exists() else None
clients_path = P / 'mesa-g57/clients-build-verification.json'
clients = json.loads(clients_path.read_text()) if clients_path.exists() else None
for artifact_report in (mesa, clients):
    if artifact_report:
        for name, proof in artifact_report['files'].items():
            assert hashlib.sha256((P / 'mesa-g57' / name).read_bytes()).hexdigest() == proof['sha256']
capture = P / 'android-20261205T215449Z'
capture_manifest = json.loads((capture / 'manifest.json').read_text())
for name in ('gpuinfo', 'gpufreq-status'):
    assert hashlib.sha256((capture / (name + '.txt')).read_bytes()).hexdigest() == capture_manifest['results'][name]['sha256']
gpuinfo = (capture / 'gpuinfo.txt').read_text().splitlines()[0]
shader_mask = re.search(r'ShaderPresent:\s*(0x[0-9a-fA-F]+)', (capture / 'gpufreq-status.txt').read_text()).group(1)
native={}
for revision in ('gpu-rails-v1','gpu-power-v1','gpu-jobs-v1','gpu-handoff-v1'):
    folder=P.parent/'xnu-bringup'/('checkpoint-20-avb-'+revision)
    path=folder/'device-test-state.json'
    if not path.exists():continue
    item=json.loads(path.read_text())
    if not all(item.get(k) for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged')):continue
    assert item['image_sha256']==json.loads((folder/'build-verification.json').read_text())['image_sha256']
    native[revision]={'image_sha256':item['image_sha256'],'log_sha256':hashlib.sha256((folder/'device-console-ramoops.txt').read_bytes()).hexdigest(),
        'rails_complete':item.get('gpu_rail_snapshot_complete'), 'power_cycle':item.get('gpu_power_cycle_result'),
        'power_cycle_verified':item.get('gpu_power_cycle_verified',False),'jobs':item.get('gpu_jobs_result'),
        'jobs_verified':item.get('gpu_jobs_verified',False),'normal_rooted_a_restored':True,'boot_b_hash_verified':True,'super_metadata_prefix_verified':True}
graphics = {}
for path in sorted((P.parent / 'xnu-bringup').glob('checkpoint-54-avb-ufs-system-gpu-*/gpu-render-result.json')):
    proof = json.loads(path.read_text())
    recovered = json.loads((path.parent / 'device-test-state.json').read_text())
    image = json.loads((path.parent / 'build-verification.json').read_text())
    assert proof['image_sha256'] == recovered['image_sha256'] == image['image_sha256']
    assert proof['log_sha256'] == hashlib.sha256((path.parent / 'device-console-ramoops.txt').read_bytes()).hexdigest()
    assert all(recovered.get(k) for k in ('normal_rooted_a_restored', 'boot_b_stock_hash_verified', 'shared_super_unchanged'))
    graphics[path.parent.name] = proof
service_verified = any(v['kernel_graphics_service_verified'] for v in graphics.values())
gl_verified = any(v['gpu_gl_rendering_verified'] for v in graphics.values())
ui_verified = any(v['coreanimation_gpu_backend_verified'] for v in graphics.values())
result = {
    'hardware_acceleration_enabled': False, 'gpu_job_execution_verified': any(v['jobs_verified'] for v in native.values()),
    'phone': 'CUBOT KINGKONG 9 / MT6789',
    'android_reported_gpu': gpuinfo,
    'android_reported_shader_mask': shader_mask,
    'android_capture': 'android-20261205T215449Z',
    'boot_power_domains': domains,
    'gpu_pll_programmed_mhz': programmed_mhz,
    'frequency_scope': 'Decoded register configuration using vendor PCW formula; no GPU clock-frequency measurement',
    'boot_pmic_rails_measured': any(v['rails_complete'] for v in native.values()),
    'native_gpu_tests':native,
    'native_graphics_tests': graphics,
    'kernel_graphics_service_verified': service_verified,
    'gpu_gl_rendering_verified': gl_verified,
    'coreanimation_gpu_backend_verified': ui_verified,
    'boot_snapshot_image_sha256': state['image_sha256'],
    'boot_snapshot_log_sha256': hashlib.sha256((e / 'device-console-ramoops.txt').read_bytes()).hexdigest(),
    'normal_rooted_a_restored': True, 'boot_b_hash_verified': True,
    'super_metadata_prefix_verified': True, 'boot_b_booted_during_this_probe': False,
    'mesa_offline_build': mesa,
    'gpu_clients_offline_build': clients,
    'remaining_hardware_work': [item for passed, item in (
        (service_verified, 'Validate the G57 graphics service inside the full XNU boot.'),
        (gl_verified, 'Prove real GL pixel readback through the new Mesa/IOKit path.'),
        (ui_verified, 'Enable and verify accelerated CoreAnimation; Metal is a separate unproven path.'),
    ) if not passed] + [
        'Retest tap/release delivery, sustained interaction, and timed Android return.',
    ],
}
(P / 'status.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps({k: result[k] for k in ('hardware_acceleration_enabled', 'gpu_pll_programmed_mhz', 'normal_rooted_a_restored', 'boot_b_hash_verified')}, indent=2))
