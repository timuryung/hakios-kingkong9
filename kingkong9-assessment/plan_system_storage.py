"""Measure a possible system-image allocation; does not edit metadata or flash."""
import hashlib,json,subprocess,sys
from pathlib import Path
P=Path(__file__).resolve().parent;ROOT=P.parent
sys.path.insert(0,str(P/'dual-slot'))
from prepare_metadata import geometry,metadata
out=P/'storage-loader';out.mkdir(exist_ok=True)
result=subprocess.run([str(ROOT/'.tools/platform-tools/adb.exe'),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',
    'snapshotctl dump'],capture_output=True,check=True,timeout=30)
assert b'Update state: none' in result.stdout and b'Using snapuserd: 0' in result.stdout
result=subprocess.run([str(ROOT/'.tools/platform-tools/adb.exe'),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',
    'dd if=/dev/block/by-name/super bs=4096 count=256 2>/dev/null'],capture_output=True,check=True,timeout=30)
prefix=result.stdout
assert prefix==(P/'dual-slot/super-prefix-proposed.bin').read_bytes()
maximum,slots=geometry(prefix);regions=[]
for i in range(slots*2):
    _,_,_,parts=metadata(prefix[12288+i*maximum:12288+(i+1)*maximum])
    for name,part in parts.items():
        for sectors,kind,start,source in part['extents']:
            regions.append((start*512,(start+sectors)*512))
align=1<<20
start=(max(b for a,b in regions)+align-1)&~(align-1)
capacity=9663676416
system=(P/'components/system.apfs').stat().st_size
root=(P/'components/root.apfs').stat().st_size
needed=(align+root+system+align-1)&~(align-1)
assert all(start>=b for a,b in regions)
gpt=json.loads((out/'gpt-reference.json').read_text())
superpart=next(x for x in gpt['partitions'] if x['name']=='super')
report={'planning_only':True,'device_writes':False,'metadata_copies_checked':slots*2,
        'snapshot_update_state':'none','super_prefix_sha256':hashlib.sha256(prefix).hexdigest(),
        'super_bytes':capacity,'free_tail_start_bytes':start,'free_tail_bytes':capacity-start,
        'system_image_bytes':system,'root_image_bytes':root,'proposed_allocation_bytes':needed,
        'fits_without_overlapping_any_existing_extent':start+needed<=capacity,
        'ufs_lun':2,'ufs_block_bytes':4096,
        'candidate_first_lba':superpart['first_lba']+start//4096,
        'candidate_end_lba_exclusive':superpart['first_lba']+(start+needed)//4096,
        'not_applied':'No partition was created; no image bytes or LP metadata were written.',
        'remaining_requirements':['Prove native UFS read and complete controller-state restoration',
            'Validate new partition metadata and unchanged Android mappings in every slot',
            'Agree the persistent storage change before applying it; earlier experiments wrote boot_a only',
            'Validate full-image loading, APFS mounting and Apple userspace independently']}
(out/'system-storage-plan.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
