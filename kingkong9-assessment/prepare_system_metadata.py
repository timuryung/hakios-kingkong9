"""Prepare (never apply) an added read-only Darwin allocation in free super space.

Every existing Android partition record, extent and group is retained. The new
allocation is identical across all three metadata slots and their backups.
"""
import hashlib,json,struct,sys
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P/'dual-slot'))
from prepare_metadata import geometry,metadata
OUT=P/'storage-loader/metadata-proposal';OUT.mkdir(exist_ok=True)
plan=json.loads((P/'storage-loader/system-storage-plan.json').read_text())
assert plan['planning_only'] and plan['fits_without_overlapping_any_existing_extent']
prefix=(P/'dual-slot/super-prefix-proposed.bin').read_bytes()
assert hashlib.sha256(prefix).hexdigest()==plan['super_prefix_sha256']
maximum,slots=geometry(prefix);patched=bytearray(prefix);proof=[]
for index in range(slots*2):
    at=12288+index*maximum;before=prefix[at:at+maximum]
    hs,ts,descriptors,old_parts=metadata(before)
    assert 'darwin' not in old_parts
    tables=before[hs:hs+ts]
    original=[tables[o:o+n*s] for o,n,s in descriptors]
    (_,pn,pe),(_,en,ee),(_,gn,ge),(_,bn,be)=descriptors
    start=plan['free_tail_start_bytes']//512;sectors=plan['proposed_allocation_bytes']//512
    for part in old_parts.values():
        for size,kind,position,source in part['extents']:
            assert position+size<=start
    entries=[
        original[0]+struct.pack('<36sIIII',b'darwin',1,en,1,gn),
        original[1]+struct.pack('<QIQI',sectors,0,start,0),
        original[2]+struct.pack('<36sIQ',b'darwin',0,plan['proposed_allocation_bytes']),
        original[3]]
    counts=[pn+1,en+1,gn+1,bn];sizes=[pe,ee,ge,be]
    newtables=b''.join(entries);header=bytearray(before[:hs]);cursor=0
    for table_offset,entry,count,size in zip((80,92,104,116),entries,counts,sizes):
        struct.pack_into('<III',header,table_offset,cursor,count,size);cursor+=len(entry)
    struct.pack_into('<I',header,44,len(newtables));header[48:80]=hashlib.sha256(newtables).digest()
    header[12:44]=bytes(32);header[12:44]=hashlib.sha256(header).digest()
    assert hs+len(newtables)<=maximum
    result=bytes(header)+newtables+bytes(maximum-hs-len(newtables))
    _,_,_,parts=metadata(result)
    assert {k:v for k,v in parts.items() if k!='darwin'}==old_parts
    for table,old in zip(entries,original):assert table.startswith(old)
    patched[at:at+maximum]=result
    (OUT/f'copy-{index}.bin').write_bytes(result)
    (OUT/f'copy-{index}-inspect.img').write_bytes(prefix[4096:8192]+result)
    proof.append({'copy':index,'offset':at,'existing_partition_mappings_identical':True,
                  'existing_table_records_identical':True,'darwin':parts['darwin'],
                  'sha256':hashlib.sha256(result).hexdigest()})
assert patched[:12288]==prefix[:12288] and patched[12288+slots*2*maximum:]==prefix[12288+slots*2*maximum:]
for i in range(slots):
    assert (OUT/f'copy-{i}.bin').read_bytes()==(OUT/f'copy-{i+slots}.bin').read_bytes()
(OUT/'super-prefix-proposed.bin').write_bytes(patched)
report={'prepared_only':True,'device_writes':False,'partition_name':'darwin','readonly':True,
        'allocation_bytes':plan['proposed_allocation_bytes'],
        'current_prefix_sha256':hashlib.sha256(prefix).hexdigest(),
        'candidate_prefix_sha256':hashlib.sha256(patched).hexdigest(),
        'android_boot_images_modified':False,'android_data_extents_modified':False,
        'copies':proof,'android_liblp_validation':'pending','applied':False}
(OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='copies'},indent=2))
