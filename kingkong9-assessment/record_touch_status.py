"""Record actual FT ID/report results only after Android recovery is verified."""
import argparse,hashlib,json,re
from pathlib import Path
P=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('revision');args=ap.parse_args()
assert re.fullmatch(r'ufs-system-fb-v\d+',args.revision)
e=P/('xnu-bringup/checkpoint-54-avb-'+args.revision)
b=json.loads((e/'build-verification.json').read_text())
s=json.loads((e/'device-test-state.json').read_text())
assert s['image_sha256']==b['image_sha256'] and b.get('native_ft_id_probe')
assert all(s[k] for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
raw=(e/'device-console-ramoops.txt').read_bytes();log=raw.decode(errors='replace')
m=re.search(r'KK9 FT final: attempted=(\d+) status=(\d+) id=(0x[0-9a-f]+|0) restored=(\d+) clock_failed=(\d+)',log)
assert m,'No final FT result captured'
attempted,status,ident,restored,clock_failed=[int(v,0) for v in m.groups()]
passed=bool(attempted and status==0 and ident==0x87 and restored and not clock_failed)
t=re.search(r'KK9 FT touch final: packets=(\d+) invalid=(\d+) down=(\d+) move=(\d+) up=(\d+) failures=(\d+) primed=(\d+) restored=(\d+)',log)
stats=dict(zip(('packets','invalid','down','move','up','failures','primed','restored'),map(int,t.groups()))) if t else None
p=re.search(r'KK9 FT pins: mode=(\S+) dir=(\S+) dout=(\S+) eh=(\S+) resetmode=(\S+) din=(\S+) rejected=(\S+)',log)
pins=dict(zip(('mode','dir','dout','eh','resetmode','din','rejected'),(int(v,0) for v in p.groups()))) if p else None
r=re.search(r'KK9 FT reset: prepared=(\d+) changed=(\d+) original=(\S+) restored=(\d+)',log)
reset=dict(zip(('prepared','changed','original','restored'),(int(v,0) for v in r.groups()))) if r else None
if b.get('native_ft_reset_release'):passed=bool(passed and reset and reset['restored'])
q=re.search(r'KK9 input queue: read=(\d+) dropped=(\d+) high_water=(\d+) pending=(\d+) max_age_us=(\d+) mean_age_us=(\d+)',log)
queue=dict(zip(('read','dropped','high_water','pending','max_age_us','mean_age_us'),map(int,q.groups()))) if q else None
reject=re.search(r'KK9 FT rejected: all_ff=(\d+) format=(\d+) standard=(\d+)',log)
rejections=dict(zip(('all_ff','format','standard'),map(int,reject.groups()))) if reject else None
calibration=[dict(zip(('index','finger','x','y','ticks'),map(int,row))) for row in
             re.findall(r'KK9 FT calibration down: n=(\d+) id=(\d+) x=(\d+) y=(\d+) ticks=(\d+)',log)]
rejected_samples=re.findall(r'KK9 FT rejected sample \d+: ([0-9a-f]{124})',log)
late=[float(n) for n in re.findall(r'from\s+([0-9.]+) seconds in the past',log)]
observation_path=e/'user-touch-observation.json'
observation=json.loads(observation_path.read_text()) if observation_path.exists() else None
if observation:assert observation['image_sha256']==b['image_sha256']
result={'evidence':e.relative_to(P).as_posix(),'image_sha256':b['image_sha256'],
        'kernel_sha256':b['xnu_sha256'],'log_sha256':hashlib.sha256(raw).hexdigest(),
        'native_id_read_passed':passed,'attempted':bool(attempted),'status':status,'id_byte':ident,
        'native_pin_state_restored':bool(restored),'clock_failed':bool(clock_failed),
        'report_polling_enabled':b.get('native_ft_touch',False),'touch_statistics':stats,
        'input_queue_statistics':queue,'rejected_report_classes':rejections,
        'calibration_down_samples':calibration,'rejected_report_samples':rejected_samples,
        'backboard_lateness_seconds':late,
        'boot_pin_snapshot':pins,
        'reset_state':reset,
        'native_reset_state_restored':bool(reset and reset['restored']) if b.get('native_ft_reset_release') else None,
        'user_observation':observation,'normal_rooted_a_restored':True,
        'touch_ui_response_reported':bool(observation and observation.get('touch_response_reported')),
        'touch_accuracy_reported':bool(observation and observation.get('accurate_touch_confirmed')),
        'boot_b_hash_verified':True,'shared_super_metadata_verified':True,
        'scope':'Actual controller communication; UI response requires separate user confirmation.'}
(e/'touch-result.json').write_text(json.dumps(result,indent=2)+'\n')
for name in ('components/manifest.json','port-draft/readiness.json','storage-loader/status.json'):
    path=P/name;data=json.loads(path.read_text());data['touch_hardware']=result
    if name=='components/manifest.json' and b.get('native_ft_touch'):
        data['current_kernel_device_boot_tested']=data['files']['xnu-arm64.experimental.macho']['sha256']==b['xnu_sha256']
        data['device_boot_tested']=data['current_kernel_device_boot_tested']
        if data['current_kernel_device_boot_tested']:
            data['current_kernel_hardware_evidence']=[(e/'device-test-state.json').relative_to(P).as_posix()]
        data['device_test_scope']='Bounded XNU/Apple userspace with native input; UI accuracy and freezes recorded separately.'
    path.write_text(json.dumps(data,indent=2)+'\n')
print(json.dumps(result,indent=2))
