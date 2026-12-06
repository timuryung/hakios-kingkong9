"""WMT mode reply and AP BTIF rollback evidence; not Wi-Fi connectivity."""
import re
OFFSETS=[0xc,4,0x48,0x4c,0x60,0x6c]
MASKS=[0xffffffff,3,1,7,255,1]
def has_reply(rx):
    at=0
    while at+4<=len(rx):
        if rx[at]&0xc0!=0x80:at+=1;continue
        task=(rx[at+1]>>4)&7;size=((rx[at+1]&15)<<8)|rx[at+2]
        at+=4
        if not size:continue
        if size>64 or at+size+2>len(rx):return False
        if task==4 and rx[at:at+size]==[2,4,6,0,0,4,0x11,0,0,0]:return True
        at+=size+2
    return False
def parse(log):
    keys=['prepared','sent','reply','restored','stage','rx_count','clock_before','clock_after','lsr']
    m=re.search(b'WiFi BTIF: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in keys),log)
    fields=dict(zip(keys,(int(v,16) for v in m.groups()))) if m else {}
    rows=[dict(offset=int(o,16),before=int(b,16),after=int(a,16)) for o,b,a in re.findall(rb'WiFi BTIF state: offset=(0x[0-9a-f]+) before=(0x[0-9a-f]+) after=(0x[0-9a-f]+)',log)]
    line=re.search(rb'WiFi BTIF RX:([^\r\n]*)',log)
    rx=[int(v,16) for v in re.findall(rb'0x[0-9a-f]+',line[1])] if line else []
    complete=bool(m and all(fields[k]==1 for k in keys[:4]) and fields['stage']==5 and
        fields['clock_before']==fields['clock_after'] and
        [r['offset'] for r in rows]==OFFSETS and all((r['before']&mask)==(r['after']&mask) for r,mask in zip(rows,MASKS)) and
        fields['rx_count']==len(rx) and len(rx)<=128 and all(x<=255 for x in rx) and has_reply(rx))
    return {'complete':complete,**fields,'registers':rows,'rx':rx,'wifi_functional':False,'radio_function_enabled':False}
