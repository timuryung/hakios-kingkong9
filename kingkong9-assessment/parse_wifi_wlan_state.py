import re
OFFSETS=[0x4208,0x4200,0x4204,0x4154,0x4100,0x4160,0x41f4,0x4260,0x4264,0x40a8]
def parse(log):
    keys=['entered','owned','restored','idle','rings_empty','stage','before','after']
    m=re.search(b'WiFi WLAN state: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in keys),log)
    fields=dict(zip(keys,(int(v,16) for v in m.groups()))) if m else {}
    controls=[dict(offset=int(a,16),value=int(v,16)) for a,v in re.findall(rb'WiFi WLAN control: offset=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
    rings=[dict(index=int(i,16),words=[int(v,16) for v in re.findall(rb'0x[0-9a-f]+',data)]) for i,data in
        re.findall(rb'WiFi WLAN ring: index=(0x[0-9a-f]+) words:([^\r\n]*)',log)]
    complete=bool(m and fields['entered']==fields['owned']==fields['restored']==1 and fields['stage']==4
        and fields['before']!=0xffffffff and fields['after']!=0xffffffff and (fields['before']&1)==(fields['after']&1)
        and [r['offset'] for r in controls]==OFFSETS and all(r['value']!=0xffffffff for r in controls)
        and [r['index'] for r in rings]==list(range(20)) and all(len(r['words'])==4 and 0xffffffff not in r['words'] for r in rings))
    idle=complete and controls[0]['value']&15==0
    empty=complete and all(r['words'][1:]==[0,0,0] for r in rings)
    ready=bool(complete and idle and empty and fields['idle']==fields['rings_empty']==1)
    return dict(complete=complete,ready_for_dma=ready,**fields,controls=controls,rings=rings,
        dma_enabled=False,wifi_functional=False)
