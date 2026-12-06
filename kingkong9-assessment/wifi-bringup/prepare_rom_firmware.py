"""Validate this phone's ROM firmware and produce a bounded RAM-copy plan.
No phone writes. Source-file SHA256 is checked against hashes read on the phone.
Header CRC bytes are recorded, not claimed verified; their format is unresolved.
"""
from pathlib import Path
import hashlib,json,struct,sys
p=Path(__file__).resolve().parent
sys.path.insert(0,str(p.parent.parent/'xnu-kernel-mtk-helio/tools'))
from devicetree import parse as fdtparse

def decode(data,kind,expected_sha):
    if hashlib.sha256(data).hexdigest()!=expected_sha:raise ValueError('Firmware hash mismatch')
    if len(data)<=48 or len(data)%4:raise ValueError('Truncated or unaligned ROM image')
    timestamp,platform,hw,fw=struct.unpack_from('>16s4sHH',data)
    address,=struct.unpack_from('<I',data,24)
    typ,=struct.unpack_from('>I',data,28)
    expected={'mcu':(0xf0000000,4),'bt':(0xf0170000,0),'wifi':(0xf02a0000,3)}[kind]
    if platform!=b'ALPS' or (hw,fw)!=(0x8a00,0x8a00) or address!=(expected[0]|0x11) or typ!=expected[1]:raise ValueError('Wrong ROM firmware identity/header')
    payload=data[48:]
    offset=expected[0]-0xf0000000
    if offset+len(payload)>=0x500000:raise ValueError('Firmware exceeds reserved EMI')
    return dict(kind=kind,header_bytes=48,payload_bytes=len(payload),timestamp=timestamp.rstrip(b'\0').decode('ascii'),
                header_address=address,conn_address=expected[0],emi_offset=offset,hw=hw,fw=fw,type=typ,
                header_crc_bytes=data[32:48].hex(),header_crc_verified=False,
                sha256=expected_sha,payload_sha256=hashlib.sha256(payload).hexdigest()),payload

def main():
    capture=Path((p/'latest-android-capture.txt').read_text().strip())
    props=(capture/'hardware-properties.txt').read_text()
    assert '[vendor.connsys.adie.chipid]: [0x6631]' in props
    nodes=dict(fdtparse((capture/'device-tree.dtb').read_bytes()))
    assert 'flavor_bin' not in nodes['/soc/wifi@18000000'],'DT overrides platform flavor selection'
    base,size=struct.unpack('>QQ',nodes['/reserved-memory/mblock-32-consys_emi_reserved']['reg'])
    assert (base,size)==(0x7e000000,0x500000)
    files={r['file']:r for r in json.loads((capture/'firmware/manifest.json').read_text())}
    images=[];blob=bytearray()
    for kind in ('mcu','bt','wifi'):
        name=f'soc2_2_ram_{kind}_1d_1_hdr.bin';record=files[name]
        assert record['device_hash_matches']
        image,payload=decode((capture/'firmware'/name).read_bytes(),kind,record['sha256'])
        h=0xcbf29ce484222325
        for byte in payload:h=((h^byte)*0x100000001b3)&0xffffffffffffffff
        image.update(file=name,blob_offset=len(blob),physical_address=base+image['emi_offset'],fnv1a64=h)
        images.append(image);blob.extend(payload)
    spans=sorted((r['emi_offset'],r['emi_offset']+r['payload_bytes']) for r in images)
    assert all(a[1]<=b[0] for a,b in zip(spans,spans[1:]))
    plan=dict(adie=0x6631,flavor='d',flavor_source='gen4m-mt6789-plat_priv.c kalGetFwFlavorByPlat; no DT override',
              emi_base=base,emi_bytes=size,images=images,blob_bytes=len(blob),blob_sha256=hashlib.sha256(blob).hexdigest(),
              radio_mcu_release_authorized_by_plan=False,firmware_executed=False,wifi_functional=False)
    (p/'rom-firmware-payload.bin').write_bytes(blob)
    (p/'rom-firmware-plan.json').write_text(json.dumps(plan,indent=2)+'\n')
    print('Validated 3 MT6631 / soc2_2 1d images:',len(blob),'payload bytes; all hashes match phone originals.')
    print('Header size 48; MCU/BT/Wi-Fi destinations 0xf0000000/0xf0170000/0xf02a0000; no overlap.')
if __name__=='__main__':main()
