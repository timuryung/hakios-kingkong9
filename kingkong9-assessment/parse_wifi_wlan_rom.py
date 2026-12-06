"""Independent raw-log verifier for the future bounded WLAN ROM DMA probe."""
import re,struct
KEYS=['entered','backed_up','dma_enabled','stopped','memory_restored','own_restored',
      'verified','stage','error','queries','own_before','glo_before','glo_after','interrupts','hvr','fvr']

def parse(log):
    matches=list(re.finditer(b'WiFi WLAN ROM: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in KEYS),log))
    fields=dict(zip(KEYS,(int(v,16) for v in matches[0].groups()))) if len(matches)==1 else {}
    replies=[]
    for index,length,status,data in re.findall(
        rb'WiFi WLAN ROM reply: index=(0x[0-9a-f]+) length=(0x[0-9a-f]+) status=(0x[0-9a-f]+) data:([^\r\n]*)',log):
        numbers=[int(v,16) for v in re.findall(rb'0x[0-9a-f]+',data)]
        blob=bytes(numbers) if all(v<=255 for v in numbers) else b''
        index,length,status=(int(v,16) for v in [index,length,status])
        valid=False;value=None
        if index in (0,1) and len(blob)==length and 36<=length<=128 and status==0:
            rx,kind=struct.unpack_from('<HH',blob)
            event,event_kind=struct.unpack_from('<HH',blob,20)
            address,value=struct.unpack_from('<II',blob,28)
            valid=(36<=rx<=length and 16<=event<=rx-20 and kind&0xe00f==0xe000
                   and event_kind==0xe000 and blob[24]==2 and blob[25]==index+1
                   and address==0x80021000+index*4 and value==0x8a00)
        replies.append(dict(index=index,length=length,status=status,hex=blob.hex(),valid=valid,value=value))
    complete=bool(fields and all(fields[k]==1 for k in KEYS[:7]) and fields['stage']==7
        and fields['error']==0 and fields['queries']==2 and fields['own_before']!=0xffffffff
        and fields['glo_before']&15==0 and fields['glo_after']&15==0
        and fields['hvr']==fields['fvr']==0x8a00
        and [r['index'] for r in replies]==[0,1] and all(r['valid'] for r in replies))
    return dict(complete=complete,fields=fields,replies=replies,wifi_functional=False,
                main_wlan_firmware_loaded=False)
