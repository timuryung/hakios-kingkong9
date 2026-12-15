"""Validate a logged MT6789 capability response independently of the C parser."""
import re
import struct

KEYS = 'entered stage error sent verified ignored product software band5 length'.split()

def parse(log):
    rows = re.findall(b'WiFi WLAN capability: ' + b' '.join(
        k.encode() + rb'=(0x[0-9a-f]+)' for k in KEYS) + rb'\r?\n', log)
    fields = dict(zip(KEYS, (int(v,16) for v in rows[0]))) if len(rows)==1 else {}
    out = dict(complete=False, fields=fields, wifi_functional=False)
    if not fields or not 36 <= fields['length'] <= 3840:
        return out
    data = bytearray()
    for offset, blob in re.findall(rb'WiFi WLAN capability data: (0x[0-9a-f]+) ([0-9a-f]+)\r?\n',log):
        if len(data)!=int(offset,16) or len(blob)!=2*min(64,fields['length']-len(data)):
            return out
        data.extend(bytes.fromhex(blob.decode()))
    if len(data)!=fields['length']:
        return out
    length,kind=struct.unpack_from('<HH',data)
    size,typ,eid,seq=struct.unpack_from('<HHBB',data,20)
    if not (36<=length<=len(data) and 16<=size<=length-20 and kind&0xe00f==0xe000
            and (typ,eid,seq)==(0xe000,0xec,15)):
        return out
    count=struct.unpack_from('<H',data,32)[0]
    pos,end=36,20+size
    tags={}
    for _ in range(count):
        if pos+8>end:
            return out
        tag,n=struct.unpack_from('<II',data,pos)
        pos+=8
        if n>end-pos or tag in tags:
            return out
        if tag in (5,6,8):
            tags[tag]=data[pos:pos+n]
        pos+=n
    if pos!=end or any(len(tags.get(tag,()))<size for tag,size in ((5,20),(6,24),(8,12))):
        return out
    product=struct.unpack_from('<H',tags[5])[0]
    software=struct.unpack_from('<H',tags[6])[0]
    expected=dict(entered=1,stage=5,error=0,sent=1,verified=1,
                  product=product,software=software,band5=tags[8][2])
    out.update(complete=all(fields[k]==v for k,v in expected.items()) and fields['ignored']<8,
               elements=count,ht=tags[8][0],vht=tags[8][1])
    return out
