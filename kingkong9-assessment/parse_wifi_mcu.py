"""Ready signature plus reset/register restoration; never equate this to Wi-Fi."""
import re
REGS=[0x10001380,0x10001388,0x10001c14,0x180c1168,0x18002504,0x18002508,0x180c1240,0x180c1204,0x180c1200,0x180c1130,0x18002440,0x180c0284,0x1800701c]
MASKS=[0xfffff,0xfffff,0xffffffff,1,0xffffffff,0xffffffff,0x80,0xff01,0xffff,0x100,0xffffffff,0xf0000,0x80]
def parse(log):
    rows=[dict(address=int(a,16),before=int(b,16),after=int(c,16)) for a,b,c in re.findall(rb'WiFi MCU state: address=(0x[0-9a-f]+) before=(0x[0-9a-f]+) after=(0x[0-9a-f]+)',log)]
    keys=['prepared','released','ready','reset','restored','stage','initial_com','com','pc']
    m=re.search(b'WiFi MCU: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in keys),log)
    fields=dict(zip(keys,(int(v,16) for v in m.groups()))) if m else {}
    complete=bool(m and all(fields[k]==1 for k in keys[:5]) and fields['stage']==5 and fields['initial_com']!=0x1d1e and fields['com']==0x1d1e and
        [r['address'] for r in rows]==REGS and all((r['before']&mask)==(r['after']&mask) for r,mask in zip(rows,MASKS)))
    samples=[dict(ms=int(t,16),com=int(c,16),pc=int(p,16)) for t,c,p in re.findall(rb'WiFi MCU sample: ms=(0x[0-9a-f]+) com=(0x[0-9a-f]+) pc=(0x[0-9a-f]+)',log)]
    initial_pc=re.search(rb'WiFi MCU initial PC=(0x[0-9a-f]+)',log)
    return {'complete':complete,**fields,'registers':rows,'samples':samples,'initial_pc':int(initial_pc[1],16) if initial_pc else None,'wmt_communication_verified':False,'wifi_functional':False}
