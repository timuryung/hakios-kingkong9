"""Check the real full-system RAM layout and two-disk Apple DT. Host only."""
import copy,hashlib,json,struct,sys
from pathlib import Path
from prepare_system_bundle import parse_header,verify
from checkpoint_device_tree import build

P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'xnu-kernel-mtk-helio/tools'))
from devicetree import parse as parse_fdt

def layout(manifest,base,capacity,start):
    assert base<=start<base+capacity and start%16384==0
    segments={s['name']:s for s in manifest['segments']}
    assert set(segments)=={'system.apfs','root.apfs'}
    result=[];cursor=start
    # md0 is the large system with stage0; md1 is the small helper payload.
    for name,disk in [('system.apfs','RAMDisk'),('root.apfs','RAMDisk1')]:
        s=segments[name];assert s['bytes']>0 and s['bytes']%4096==0
        assert s['offset']%4096==0 and 1048576<=s['offset']<s['offset']+s['bytes']<=manifest['bytes']
        source=manifest['proposed_first_lba']+s['offset']//4096
        assert source+s['bytes']//4096<=0x100000000
        end=cursor+s['bytes'];assert end<=base+capacity
        result.append(dict(s,device_tree_property=disk,physical_address=cursor,
            first_lba=source,read_commands=(s['bytes']+65535)//65536,
            last_read_bytes=s['bytes']%65536 or 65536))
        cursor=(end+16383)&~16383
    assert base+capacity-cursor>=1<<30,'Less than 1 GiB left for XNU; reject this layout'
    return result,cursor

def main():
    bundle=P/'storage-loader/system-bundle/darwin-system.bundle'
    known=json.loads((bundle.parent/'verification.json').read_text())
    m=verify(bundle,known['manifest'])
    checkpoint=json.loads((P/'xnu-bringup/checkpoint-52-avb-ufs-apfs-v3/build-verification.json').read_text())
    cfg=checkpoint['config'];base=cfg['XNU_PHYS_BASE'];capacity=cfg['XNU_MEMORY_SIZE']
    start=(cfg['XNU_FLAT_DEST']+cfg['XNU_FLAT_SIZE']+0x1fffff)&~0x1fffff
    ranges,top=layout(m,base,capacity,start)
    nodes=dict(parse_fdt((P/'runtime-captures/20261204T223502.580730Z/live.dtb').read_bytes()))
    system,helper=[(r['physical_address'],r['bytes']) for r in ranges]
    dt,offsets,report=build(nodes,base,capacity,ramdisk=system,ramdisk1=helper)
    for r in ranges:
        off=offsets['/device-tree/chosen/memory-map/'+r['device_tree_property']]
        assert struct.unpack_from('<QQ',dt,off)==(r['physical_address'],r['bytes'])
    tests=[]
    for name,operation in [
        ('overlapping-disks',lambda:build(nodes,base,capacity,ramdisk=system,ramdisk1=system)),
        ('disk-outside-memory',lambda:build(nodes,base,capacity,ramdisk=system,ramdisk1=(base+capacity,4096))),
        ('missing-primary-disk',lambda:build(nodes,base,capacity,ramdisk1=helper)),
        ('insufficient-kernel-memory',lambda:layout(m,base,capacity,start+(1<<30))),
        ('unaligned-destination',lambda:layout(m,base,capacity,start+1))]:
        try:operation()
        except AssertionError:tests.append({'case':name,'rejected':True})
        else:raise AssertionError('Accepted '+name)
    out=P/'storage-loader/full-image-plan';out.mkdir(exist_ok=True)
    (out/'apple-device-tree.bin').write_bytes(dt)
    result={'host_only':True,'device_writes':False,'full_system_loaded':False,
        'source_bundle_sha256':known['image_sha256'],'source_segments_fully_rechecked':True,
        'base':base,'memory_bytes':capacity,'segments':ranges,'top_of_kernel_data':top,
        'remaining_kernel_memory_bytes':base+capacity-top,'device_tree':report,
        'negative_tests':tests,'native_multi_segment_loader_implemented':False,
        'required_before_boot':['Install and read back the bundle in an agreed storage location',
            'Implement bounded reads of both exact source/destination ranges and the partial final transfer',
            'Measure full-load and checksum time before selecting a safe watchdog/return budget',
            'Bind the two RAM disks and topOfKernelData to the checkpoint image',
            'Verify full-system APFS mount before attempting stage0 or Apple userspace']}
    (out/'plan.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
