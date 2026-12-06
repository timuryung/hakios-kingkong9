"""Reject damaged images and mismatched ROM headers before building a loader."""
from pathlib import Path
import hashlib,json
from prepare_rom_firmware import decode
p=Path(__file__).resolve().parent
plan=json.loads((p/'rom-firmware-plan.json').read_text())
capture=Path((p/'latest-android-capture.txt').read_text().strip())
checks=0
for r in plan['images']:
    data=(capture/'firmware'/r['file']).read_bytes()
    parsed,payload=decode(data,r['kind'],r['sha256'])
    assert len(payload)==r['payload_bytes'] and parsed['emi_offset']==r['emi_offset']
    cases=[(data[:-1],r['sha256']),(data[:48],hashlib.sha256(data[:48]).hexdigest())]
    for offset in (16,20,24,28):
        wrong=bytearray(data);wrong[offset]^=1;wrong=bytes(wrong)
        cases.append((wrong,hashlib.sha256(wrong).hexdigest()))
    for damaged,sha in cases:
        try:decode(damaged,r['kind'],sha)
        except ValueError:checks+=1
        else:raise AssertionError('Invalid firmware accepted')
print('PASS: 3 original ROM images; rejected',checks,'hash/truncation/platform/version/address/type failures.')
