"""Supply power/readback/rollback proof is separate from a functional radio."""
import re
REGS=[0x1c58,0x1c5a,0x1c60,0x1d1c,0x1d1e,0x1d24,0x1e28]
def parse(log):
    rows=[{'register':int(r,16),'before':int(b,16),'after':int(a,16)} for r,b,a in
          re.findall(rb'WiFi supply: register=(0x[0-9a-f]+) before=(0x[0-9a-f]+) after=(0x[0-9a-f]+)',log)]
    end=re.search(rb'WiFi supplies: entered=(0x[0-9a-f]+) powered=(0x[0-9a-f]+) restored=(0x[0-9a-f]+) stage=(0x[0-9a-f]+) writes=(0x[0-9a-f]+) status18=(0x[0-9a-f]+) status33=(0x[0-9a-f]+)',log)
    fields=dict(zip(('entered','powered','restored','stage','writes','status18','status33'),map(lambda s:int(s,16),end.groups()))) if end else {}
    complete=bool(end and all(fields[k]==1 for k in ('entered','powered','restored')) and fields['stage']==9 and fields['writes']==14 and
        fields['status18']&0x8000 and fields['status33']&0x8000 and [r['register'] for r in rows]==REGS and all(r['before']==r['after'] for r in rows))
    return {'complete':complete,'registers':rows,**fields,'radio_power_domain_started':None if b'WiFi domain:' in log else False,'firmware_loaded':False,'wifi_functional':False}
