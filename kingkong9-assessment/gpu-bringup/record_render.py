"""Record native graphics evidence only after normal Android recovery."""
import argparse,hashlib,json,re
from pathlib import Path
ap=argparse.ArgumentParser();ap.add_argument('revision');args=ap.parse_args()
assert re.fullmatch('[a-z0-9-]+',args.revision)
p=Path(__file__).resolve().parent.parent/'xnu-bringup'/('checkpoint-54-avb-'+args.revision)
b=json.loads((p/'build-verification.json').read_text());s=json.loads((p/'device-test-state.json').read_text())
assert b['gpu_xnu'] and b['image_sha256']==s['image_sha256']
assert all(s.get(k) for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
raw=(p/'device-console-ramoops.txt').read_bytes();log=raw.decode(errors='replace')
stats=[list(map(int,v)) for v in re.findall(r'mali: step (\d+) of 6; user space says (\d+).*?; (\d+) clients, (\d+) buffers, (\d+) job chains \((\d+) failed\)',log)]
triangle=[list(map(int,v)) for v in re.findall(r'mali: gl_test drew on THE MALI; (\d+)%.*?middle pixel red (\d+) green (\d+) blue (\d+) alpha (\d+)',log)]
sparse=[int(v) for v in re.findall(r'KK9 GPU sparse mapping jobs: (\d+)/4 passed',log)]
sparse_addresses=[{'index':int(i),'gpu_address':int(va,16),'physical_address':int(pa,16)} for i,va,pa in
    re.findall(r'KK9 GPU sparse test: index=(\d+) va=(0x[0-9a-f]+) pa=(0x[0-9a-f]+)',log)]
reset='GPU XNU shutdown: reset=0x0000000000000001' in log
triangle_verified=bool(stats and triangle and stats[-1][0]==6 and stats[-1][4]>=3 and stats[-1][5]==0 and
    24<=triangle[-1][0]<=28 and all(v>20 for v in triangle[-1][1:4]) and triangle[-1][4]==255 and reset and s.get('gpu_power_cycle_verified'))
rendered=triangle_verified and stats[-1][1]==1
contexts=re.findall(r'hakios-gl: an OpenGL ES[^\n]+',log)
summaries=re.findall(r'hakios-gl: after (\d+) frames: ([^\n]+)',log)
ui_backend=bool(b.get('gpu_render_requested') and rendered and any('Mali' in line for line in contexts) and
    any(int(frames)>=2 and '; 0 errors' in details for frames,details in summaries) and stats[-1][4]>=10)
frame_rates=[list(map(int,values)) for values in re.findall(r'MiniIOMobileFramebuffer: (\d+) frames in (\d+) ms \((\d+) a second\), (\d+) us each in the driver',log)]
result={'image_sha256':b['image_sha256'],'kernel_sha256':b['xnu_sha256'],'log_sha256':hashlib.sha256(raw).hexdigest(),
    'kernel_graphics_service_verified':bool(stats and stats[-1][0]==6),
    'gpu_user_job_verified':bool(stats and stats[-1][1]==1),'gpu_statistics':stats,
    'sparse_mapping_jobs_verified':bool(sparse and sparse[-1]==4),
    'sparse_mapping_job_samples':sparse,'sparse_mapping_addresses':sparse_addresses,
    'triangle_readback':triangle,'gpu_triangle_readback_verified':triangle_verified,'gpu_gl_rendering_verified':rendered,
    'coreanimation_gpu_backend_verified':ui_backend,'coreanimation_contexts':contexts,'coreanimation_summaries':summaries,
    'frame_rate_samples':frame_rates,'frame_rate_scope':'Observed display submissions; idle intervals are not a controlled performance benchmark',
    'accelerated_ios_ui_visually_verified':False,'gpu_reset_verified':reset,
    'normal_rooted_a_restored':True,'boot_b_hash_verified':True,'super_metadata_prefix_verified':True}
(p/'gpu-render-result.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
