"""Prepare exact installation/rollback writes and simulate interrupted metadata updates.

Host only: no ADB, Fastboot or block device access. Does not authorize execution.
"""
import hashlib,json,sys
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P/'dual-slot'))
from prepare_metadata import geometry,metadata
from prepare_system_bundle import verify

def sha(data):return hashlib.sha256(data).hexdigest()

def prepare(old,new,allocation,bundle):
    assert len(old)==len(new)==1048576
    maximum,slots=geometry(old);assert geometry(new)==(maximum,slots)
    assert old[:12288]==new[:12288] and old[12288+2*slots*maximum:]==new[12288+2*slots*maximum:]
    start=allocation['free_tail_start_bytes'];size=allocation['proposed_allocation_bytes']
    assert start%4096==size%4096==0 and 1048576<=start<start+size<=allocation['super_bytes']
    assert size==bundle['manifest']['bytes']
    copies=[]
    for i in range(2*slots):
        off=12288+i*maximum
        before=metadata(old[off:off+maximum])[3];after=metadata(new[off:off+maximum])[3]
        assert set(after)==set(before)|{'darwin'}
        for name,part in before.items():
            assert after[name]==part,'Android mapping changed'
            for sectors,kind,lba,source in part['extents']:
                assert kind==source==0 and (lba+sectors)*512<=start,'Bundle overlaps Android'
        assert after['darwin']=={'attributes':1,'extents':[(size//512,0,start//512,0)],'bytes':size}
        copies.append({'copy':i,'offset':off,'bytes':maximum,'old_sha256':sha(old[off:off+maximum]),
            'new_sha256':sha(new[off:off+maximum])})
    # Complete backup copies before primary copies; every intermediate map
    # still names exactly the same Android data. Publishing follows readback.
    order=list(range(slots,2*slots))+list(range(slots))
    return {'format':1,'target_serial':'DEVICE_PRIVATE_VALUE','prepared_only':True,
        'approved':False,'applied':False,'target_block_device':'/dev/block/by-name/super',
        'current_prefix_sha256':sha(old),'proposed_prefix_sha256':sha(new),
        'bundle_sha256':bundle['image_sha256'],'bundle_offset':start,'bundle_bytes':size,
        'super_bytes':allocation['super_bytes'],'copies':copies,'metadata_write_order':order,
        'partition_name':'darwin','partition_readonly':True,
        'preconditions':['Normal rooted Android A with the saved full boot A hash',
            'Saved stock boot B hash and exact known current super prefix',
            'Exact recorded GPT prefix, model, UFS geometry and super size',
            'No OTA or snapshot operation; battery at least 50 percent and USB power',
            'Full host and staged-device bundle SHA-256 checks',
            'Explicit approval of this storage expansion beyond boot_a'],
        'apply_sequence':['Back up the exact live 1 MiB prefix and bind a durable journal to this plan',
            'Write only the bundle range in currently unallocated super space; flush',
            'Read and SHA-256 verify the complete written bundle before publishing any map',
            'Write and read back each complete 64 KiB metadata copy in metadata_write_order',
            'Verify the complete proposed prefix, all Android maps and both boot hashes',
            'Boot-test Android A and B before an experimental full-system boot'],
        'rollback_sequence':['Return to the saved normal Android boot A first if a diagnostic is installed',
            'Check the journal, known A/B hashes and that no OTA or other metadata writer has run',
            'Restore original metadata copies, backups first, then primaries, with readback after each',
            'Verify the exact original 1 MiB prefix and Android A/B hashes',
            'Leave the now-unreferenced bundle bytes in free space; no bulk erase is needed'],
        'limitations':['A and B share Android system extents; B is not a separate system backup',
            'This plan does not boot iOS; install_system_bundle.py executes only the bounded storage transaction',
            'Power loss or USB loss requires journal-guided recovery before another write']}

def main():
    old=(P/'dual-slot/super-prefix-proposed.bin').read_bytes()
    new=(P/'storage-loader/metadata-proposal/super-prefix-proposed.bin').read_bytes()
    allocation=json.loads((P/'storage-loader/system-storage-plan.json').read_text())
    bundle=json.loads((P/'storage-loader/system-bundle/verification.json').read_text())
    assert sha(old)==allocation['super_prefix_sha256']
    verify(P/'storage-loader/system-bundle/darwin-system.bundle',bundle['manifest'])
    plan=prepare(old,new,allocation,bundle)
    tests=[];working=bytearray(old)
    for count,i in enumerate(plan['metadata_write_order'],1):
        c=plan['copies'][i];off=c['offset'];n=c['bytes'];working[off:off+n]=new[off:off+n]
        # Validate all six copies, including every partially published state.
        for other in plan['copies']:
            at=other['offset'];parts=metadata(working[at:at+n])[3]
            baseline=metadata(old[at:at+n])[3]
            assert all(parts[k]==v for k,v in baseline.items())
        rollback=bytearray(working)
        for j in plan['metadata_write_order']:
            at=plan['copies'][j]['offset'];rollback[at:at+n]=old[at:at+n]
        assert rollback==old
        tests.append({'case':f'interruption-after-copy-{count}','android_maps_preserved':True,'rollback_exact':True})
    assert working==new
    # Reject malformed proposals and an allocation overlapping Android.
    for name,change in [('corrupt-metadata',lambda:(new[:12300]+bytes([new[12300]^1])+new[12301:],allocation)),
                        ('overlap-android',lambda:(new,dict(allocation,free_tail_start_bytes=1048576)))]:
        bad,where=change()
        try:prepare(old,bad,where,bundle)
        except AssertionError:tests.append({'case':name,'rejected':True})
        else:raise AssertionError('Accepted '+name)
    out=P/'storage-loader/install-plan';out.mkdir(exist_ok=True)
    raw=(json.dumps(plan,indent=2)+'\n').encode();(out/'plan.json').write_bytes(raw)
    (out/'verification.json').write_text(json.dumps({'plan_sha256':sha(raw),'device_writes':False,'tests':tests},indent=2)+'\n')
    print(json.dumps({'plan_sha256':sha(raw),'tests':tests,'bundle_offset':plan['bundle_offset'],'bundle_bytes':plan['bundle_bytes']},indent=2))

if __name__=='__main__':main()
