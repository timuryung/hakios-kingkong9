"""Independent planned log validator; no main WLAN download has run natively yet."""
import re,struct
KEYS=['entered','source_ok','configured','dma_bytes','emi_bytes','started','ready','stage','error',
      'source_hash','before','after','tx','rx','stream_error']
def parse(log):
    rows=list(re.finditer(b'WiFi WLAN download: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in KEYS),log))
    fields=dict(zip(KEYS,(int(v,16) for v in rows[0].groups()))) if len(rows)==1 else {}
    replies=[];sequences=[3,6,8,14]
    for index,length,status,data in re.findall(
        rb'WiFi WLAN download reply: index=(0x[0-9a-f]+) length=(0x[0-9a-f]+) status=(0x[0-9a-f]+) data:([^\r\n]*)',log):
        numbers=[int(v,16) for v in re.findall(rb'0x[0-9a-f]+',data)]
        blob=bytes(numbers) if all(v<=255 for v in numbers) else b''
        index,length,status=(int(v,16) for v in [index,length,status]);valid=False
        if index in range(4) and len(blob)==length and 32<=length<=128:
            rx,kind=struct.unpack_from('<HH',blob)
            event,event_kind=struct.unpack_from('<HH',blob,20)
            valid=(32<=rx<=length and 12<=event<=rx-20 and kind&0xe00f==0xe000
                   and event_kind==0xe000 and blob[24]==1 and blob[25]==sequences[index]
                   and blob[28]==status==0)
        replies.append(dict(index=index,length=length,status=status,hex=blob.hex(),valid=valid))
    expected=dict(entered=1,source_ok=1,configured=3,dma_bytes=13824,emi_bytes=683856,
                  started=1,ready=1,stage=8,error=0,source_hash=0x6c4b2e1d59415bf5,tx=12,rx=4,stream_error=0)
    complete=bool(fields and all(fields[k]==v for k,v in expected.items())
        and fields['before']!=0xffffffff and fields['before']&6!=6
        and fields['after']!=0xffffffff and fields['after']&6==6
        and [r['index'] for r in replies]==list(range(4)) and all(r['valid'] for r in replies))
    return dict(complete=complete,fields=fields,replies=replies,wifi_functional=False,
                full_driver_or_network_test=False)
