"""Parse evidence without treating an incomplete diagnostic as a working radio."""
import re
PMIC=[0xa,0x1c58,0x1c66,0x1d1c,0x1d2a,0x1d2c,0x1d88,0x1d96,0x1e28,0x1e8c]
ALWAYS=[0x1000616c,0x10006170,0x10006304,0x10001220,0x10001228,0x10001250,
        0x10001258,0x10001380,0x10001388,0x10001398,0x1000139c,0x10001f00]
def parse(log):
    rails=[{'register':int(r,16),'status':int(s,16),'value':int(v,16)} for r,s,v in
           re.findall(rb'WiFi rail: register=(0x[0-9a-f]+) status=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
    always=[{'address':int(a,16),'value':int(v,16)} for a,v in
            re.findall(rb'WiFi state: address=(0x[0-9a-f]+) value=(0x[0-9a-f]+)',log)]
    end=re.search(rb'WiFi snapshot complete: count=(0x[0-9a-f]+) channel_idle=(0x[0-9a-f]+)',log)
    complete=bool(end and int(end[1],16)==10 and int(end[2],16)==1 and
        [r['register'] for r in rails]==PMIC and all(r['status']==0 for r in rails) and
        rails[0]['value']>>8==0x66 and [r['address'] for r in always]==ALWAYS)
    values={r['address']:r['value'] for r in always}
    return {'complete':complete,'rails':rails,'always_on_registers':always,
        'channel_idle':bool(end and int(end[2],16)==1),
        'connectivity_domain_off_at_entry':all(a in values and not(values[a]&2) for a in ALWAYS[:2]),
        'power_or_clock_writes':False,'pmic_writes':False,'radio_aperture_accessed':False,
        'firmware_loaded':False,'wifi_functional':False}
