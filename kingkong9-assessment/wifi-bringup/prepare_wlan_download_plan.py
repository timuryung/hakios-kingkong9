"""Prepare the exact phone-verified main WLAN image; no device access."""
import hashlib,json,struct,re
from pathlib import Path
p=Path(__file__).resolve().parent
capture=Path((p/'latest-android-capture.txt').read_text().strip())/'firmware'
name='WIFI_RAM_CODE_soc2_2_1d_1.bin';data=(capture/name).read_bytes()
digest=hashlib.sha256(data).hexdigest()
assert digest=='453912e5f79ba313986a8a6047a22f4d8033300f6db728f281a7f1c2ee92c37b'
record=next(r for r in json.loads((capture/'manifest.json').read_text()) if r['file']==name)
assert record['device_hash_matches'] and record['sha256']==digest
common=data[-36:];assert common[:5]==bytes([14,0,5,2,1])
tail=len(data)-36-5*40;offset=0;regions=[]
expected=[(0x77000,3728,0x27),(0x02013400,272,7),(0x40100000,9824,7),
          (0xf02f0000,520464,0x80),(0xf0386000,163392,0x80)]
for index,(address,length,feature) in enumerate(expected):
    row=tail+index*40
    assert struct.unpack_from('<III',data,row)==(0,0,0)
    assert struct.unpack_from('<II',data,row+16)==(address,length) and data[row+24]==feature
    assert offset+length<=tail and length%4==0
    block=data[offset:offset+length]
    item=dict(index=index,source_offset=offset,bytes=length,device_address=address,
              feature=feature,sha256=hashlib.sha256(block).hexdigest())
    if feature&128:
        physical=0x7e000000+(address&0xffffff)
        assert 0x7e2f0000<=physical and physical+length<=0x7e500000
        item.update(method='emi-copy',physical_address=physical,readback_required=True)
    else:
        assert feature&1 and not feature&0xc0
        item.update(method='rom-dma',data_mode=0x8000000f,
                    chunks=[dict(source_offset=offset+n,bytes=min(2048,length-n)) for n in range(0,length,2048)],
                    config_ack_required=True)
    regions.append(item);offset+=length
assert offset==697680 and tail-offset==136
payload=data[:offset];(p/'wlan-download-payload.bin').write_bytes(payload)
fnv=0xcbf29ce484222325
for value in payload:fnv=((fnv^value)*0x100000001b3)&0xffffffffffffffff
bus_source=(p/'reference-mt6789/gen4m-soc2_1x1.c').read_bytes()
mapping=bus_source.split(b'soc2_1x1_bus2chip_cr_mapping[] = {',1)[1].split(b'};',1)[0]
rows=[tuple(int(v,16) for v in row) for row in re.findall(rb'\{(0x[0-9A-Fa-f]+), (0x[0-9A-Fa-f]+), (0x[0-9A-Fa-f]+)\}',mapping)]
ready_chip=0x81021140
matches=[0x18000000+bus+ready_chip-chip for chip,bus,size in rows if chip<=ready_chip<chip+size]
assert matches==[0x180c1140]
result=dict(firmware=name,firmware_sha256=digest,firmware_bytes=len(data),
    payload_bytes=len(payload),payload_sha256=hashlib.sha256(payload).hexdigest(),payload_fnv64=fnv,
    regions=regions,entry=0x77000,start_override=1,
    firmware_ready_chip_address=ready_chip,firmware_ready_physical_address=matches[0],
    bus_map_source_sha256=hashlib.sha256(bus_source).hexdigest(),
    firmware_ready_mask=6,firmware_ready_value=6,
    hardware_download_attempted=False,wifi_functional=False,
    rollback='Enclosing MCU reset and full5MiB CONN EMI restore; WLAN DMA RAM restore after poweroff',
    cautions=['Validate ROM DMA transport before enabling download.',
              'Firmware version/config acknowledgment is not a network connection.',
              'Persistent XNU handoff requires backup outside XNU allocator/full-system buffers.'])
(p/'wlan-download-plan.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(dict(payload_bytes=len(payload),sha256=result['payload_sha256'],fnv64=hex(fnv),
    dma_bytes=sum(r['bytes'] for r in regions if r['method']=='rom-dma'),
    emi_bytes=sum(r['bytes'] for r in regions if r['method']=='emi-copy'),hardware_download_attempted=False),indent=2))
