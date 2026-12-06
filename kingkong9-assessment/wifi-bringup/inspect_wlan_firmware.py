"""Inspect the phone-verified SOC2_2 1d image; no download or hardware access."""
from pathlib import Path
import struct,hashlib,json
p=Path(__file__).resolve().parent
capture=Path((p/'latest-android-capture.txt').read_text().strip())/'firmware'
name='WIFI_RAM_CODE_soc2_2_1d_1.bin'
record=next(r for r in json.loads((capture/'manifest.json').read_text()) if r['file']==name)
data=(capture/name).read_bytes()
assert record['device_hash_matches'] and hashlib.sha256(data).hexdigest()==record['sha256']
assert len(data)>=76
common=data[-36:];chip,eco,count,version,flags=common[:5]
assert 0<count<=8 and len(data)>=36+count*40
tail=len(data)-36-count*40
regions=[];at=0;entry=0
for n in range(count):
    crc,real,block=struct.unpack_from('<III',data,tail+n*40)
    address,size=struct.unpack_from('<II',data,tail+n*40+16)
    feature=data[tail+n*40+24]
    assert at+size<=tail and address+size<=1<<32
    emi=bool(feature&128);skip=bool(feature&64)
    if emi and not skip:assert 0xf0000000<=address and address+size<=0xf0500000
    if feature&32:
        assert not entry;entry=address
    regions.append(dict(index=n,source_offset=at,bytes=size,address=hex(address),feature=hex(feature),
        to_emi=emi,skip=skip,source_sha256=hashlib.sha256(data[at:at+size]).hexdigest(),
        crc_field=hex(crc),real_size=real,block_size=block,crc_verified=False))
    at+=size
result=dict(file=name,sha256=record['sha256'],bytes=len(data),chip_info=chip,eco=eco,format_version=version,
    format_flags=flags,firmware_version=common[7:17].rstrip(b'\0').decode('ascii'),
    build_date=common[17:32].rstrip(b'\0').decode('ascii'),regions=regions,entry=hex(entry),
    extra_release_info_bytes=tail-at,hardware_download_attempted=False,wifi_functional=False,
    init_rx_descriptor_bytes=20,init_event_bytes=8,event_header_bytes=12,tx_append_bytes=32)
(p/'wlan-firmware-inspection.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
