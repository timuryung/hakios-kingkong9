"""Prepare and read back a host-only UFS image bundle. Never accesses a device.

Format v1: 1 MiB header, then root.apfs, then system.apfs, zero tail padding.
Header: magic[8], version:u32le, JSON length:u32le, JSON SHA256[32],
zero to byte 4096, canonical UTF-8 JSON, zero to byte 1048576.
Hashes detect corruption, not authenticity. This is not an Android boot image.
"""
import hashlib,json,struct
from pathlib import Path

P=Path(__file__).resolve().parent
OUT=P/'storage-loader/system-bundle'
BLOCK=4096
HEADER=1<<20
MAGIC=b'HKUFS001'

def digest_file(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()

def parse_header(header,total):
    assert len(header)==HEADER and header[:8]==MAGIC,'Invalid bundle magic/header'
    version,length=struct.unpack_from('<II',header,8)
    assert version==1 and 0<length<=HEADER-BLOCK,'Unsupported header'
    raw=header[BLOCK:BLOCK+length]
    assert hashlib.sha256(raw).digest()==header[16:48],'Manifest checksum'
    assert not any(header[48:BLOCK]) and not any(header[BLOCK+length:]),'Header padding'
    m=json.loads(raw)
    assert m['format']==1 and m['block_bytes']==BLOCK and m['bytes']==total
    assert total%BLOCK==0 and m['target']=='CUBOT KINGKONG 9 / MT6789'
    assert m['ufs_lun']==2 and m['host_only'] is True
    cursor=HEADER
    assert [s['name'] for s in m['segments']]==['root.apfs','system.apfs']
    for s in m['segments']:
        assert s['offset']==cursor and s['bytes']>0 and s['bytes']%BLOCK==0
        assert s['offset']%BLOCK==0 and len(bytes.fromhex(s['sha256']))==32
        cursor+=s['bytes']
        assert cursor<=total
    assert total-cursor<HEADER,'Excess trailing data'
    return m

def verify(path,expected=None):
    with path.open('rb') as f:
        header=f.read(HEADER)
        m=parse_header(header,path.stat().st_size)
        if expected is not None:assert m==expected
        for s in m['segments']:
            assert f.tell()==s['offset']
            h=hashlib.sha256();left=s['bytes'];first=True
            while left:
                b=f.read(min(left,1<<20));assert b,'Truncated segment'
                if first:assert b[32:36]==b'NXSB','Missing APFS container';first=False
                h.update(b);left-=len(b)
            assert h.hexdigest()==s['sha256'],s['name']+' checksum'
        assert not any(f.read()),'Nonzero tail padding'
    return m

def main():
    OUT.mkdir(exist_ok=True)
    plan=json.loads((P/'storage-loader/system-storage-plan.json').read_text())
    metadata=json.loads((P/'storage-loader/metadata-proposal/verification.json').read_text())
    components=json.loads((P/'components/manifest.json').read_text())
    assert plan['planning_only'] and not metadata['applied']
    assert all(t['passed'] for t in metadata['android_liblp_validation'])
    segments=[];cursor=HEADER
    for name in ('root.apfs','system.apfs'):
        path=P/'components'/name;known=components['files'][name]
        assert path.stat().st_size==known['bytes'] and digest_file(path)==known['sha256']
        segments.append({'name':name,'offset':cursor,'bytes':known['bytes'],'sha256':known['sha256']})
        cursor+=known['bytes']
    m={'format':1,'target':'CUBOT KINGKONG 9 / MT6789','host_only':True,
       'ufs_lun':2,'block_bytes':BLOCK,'bytes':plan['proposed_allocation_bytes'],
       'proposed_first_lba':plan['candidate_first_lba'],
       'required_metadata_sha256':metadata['candidate_prefix_sha256'],
       'gpt_prefix_sha256':json.loads((P/'storage-loader/gpt-reference.json').read_text())['prefix_sha256'],
       'segments':segments}
    raw=json.dumps(m,sort_keys=True,separators=(',',':')).encode()
    header=MAGIC+struct.pack('<II',1,len(raw))+hashlib.sha256(raw).digest()
    header+=bytes(BLOCK-len(header))+raw+bytes(HEADER-BLOCK-len(raw))
    parse_header(header,m['bytes'])
    image=OUT/'darwin-system.bundle'
    assert not image.exists(),'Keep existing bundle; verify it rather than overwriting'
    with image.open('xb') as out:
        out.write(header)
        for s in segments:
            with (P/'components'/s['name']).open('rb') as src:
                for chunk in iter(lambda:src.read(1<<20),b''):out.write(chunk)
        out.write(bytes(m['bytes']-out.tell()))
    verify(image,m)
    # Reject a corrupt manifest, a malformed length and a truncated bundle.
    cases=[]
    bad=bytearray(header);bad[BLOCK]^=1
    for name,h,n in [('manifest-corruption',bad,m['bytes']),
                     ('truncated-image',header,m['bytes']-BLOCK),
                     ('invalid-header-length',header[:12]+struct.pack('<I',HEADER)+header[16:],m['bytes'])]:
        try:parse_header(h,n)
        except (AssertionError,ValueError):cases.append({'case':name,'rejected':True})
        else:raise AssertionError('Accepted '+name)
    report={'prepared_only':True,'device_writes':False,'flashable_boot_image':False,
            'native_loader_consumption_implemented':False,'hardware_loading_verified':False,
            'image_sha256':digest_file(image),'manifest':m,'full_segment_readback_verified':True,
            'negative_tests':cases}
    (OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
