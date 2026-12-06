"""Bind physical-button evidence to a recovered boot image, without device I/O."""
import argparse,json,re
from pathlib import Path
P=Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('revision');ap.add_argument('--mapping-evidence',type=Path);args=ap.parse_args()
assert re.fullmatch(r'ufs-system-fb-v\d+',args.revision)
e=P/('xnu-bringup/checkpoint-54-avb-'+args.revision)
b=json.loads((e/'build-verification.json').read_text())
s=json.loads((e/'device-test-state.json').read_text())
assert s['image_sha256']==b['image_sha256']
assert all(s[k] for k in ('normal_rooted_a_restored','boot_b_stock_hash_verified','shared_super_unchanged'))
log=(e/'device-console-ramoops.txt').read_text(errors='replace')
m=re.search(r'KK9 keys final: mode=(\d+) up=(\d+)/(\d+) down=(\d+)/(\d+) power=(\d+)/(\d+) failures=(\d+) drained=(\d+)',log)
assert m,'Native button final report missing'
mode,up_d,up_u,down_d,down_u,power_d,power_u,failures,drained=map(int,m.groups())
assert mode==b['native_buttons_mode']
counts={'volume_up':[up_d,up_u],'volume_down':[down_d,down_u],'power':[power_d,power_u]}
observed_path=e/'user-button-observation.json'
observation=json.loads(observed_path.read_text()) if observed_path.exists() else None
if observation:assert observation['image_sha256']==b['image_sha256']
expected=observation.get('requested_button_sequence') if observation else None
matched=bool(expected and all(counts[k]==[v,v] for k,v in expected.items()))
prior=None
if args.mapping_evidence:
    prior=json.loads(args.mapping_evidence.read_text())
    assert prior['physical_mapping_confirmed'] and prior['kernel_sha256']==b['xnu_sha256']
result={'evidence':e.relative_to(P).as_posix(),'image_sha256':b['image_sha256'],
        'kernel_sha256':b['xnu_sha256'],'mode':mode,'press_release_counts':counts,
        'transaction_failures':failures,'pending_read_drained':bool(drained),
        'requested_sequence_matched':matched,
        'physical_mapping_confirmed':bool((matched or prior) and failures==0 and drained),
        'prior_mapping_evidence':str(args.mapping_evidence) if prior else None,
        'ios_events_enabled':mode==2,'ios_actions_reported_by_user':observation.get('ios_actions_reported') if observation else None,
        'captured_transitions':[{'button':int(k),'state':v,'keypad':p,'pmic_topstatus':t,'deliver':bool(int(d))}
            for k,v,p,t,d in re.findall(r'KK9 keys: button=(\d+) (down|up) keypad=(0x[0-9a-f]+|0) top=(0x[0-9a-f]+|0) deliver=(\d+)',log)],
        'normal_rooted_a_restored':True,'boot_b_hash_verified':True,
        'shared_super_metadata_verified':True,'native_touch_proven':False,
        'scope':'Native button readings and enqueue configuration; iOS actions require user confirmation.'}
(e/'button-result.json').write_text(json.dumps(result,indent=2)+'\n')
for name in ('components/manifest.json','port-draft/readiness.json','storage-loader/status.json'):
    path=P/name;data=json.loads(path.read_text());data['button_hardware']=result
    path.write_text(json.dumps(data,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k!='captured_transitions'},indent=2))
