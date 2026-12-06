"""Require native ID and rollback proof; this is not Wi-Fi connectivity proof."""
import re
REGS=[0x10006000,0x10006304,0x10007018,0x10005460,0x10005470,0x11ea0010,0x100010c8,0x10001220,0x10001250]
MASKS=[0xffff,31,0x1000,0x77777770,0x77,0x3ffffff8,1<<28,0x46000,0x400]
def parse(log):
    rows=[{'address':int(a,16),'before':int(b,16),'after':int(c,16)} for a,b,c in re.findall(rb'WiFi domain state: address=(0x[0-9a-f]+) before=(0x[0-9a-f]+) after=(0x[0-9a-f]+)',log)]
    keys=['prepared','identified','restored','stage','id','config','hw','fw','xo_before','xo_after']
    pattern=b'WiFi domain: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in keys)
    end=re.search(pattern,log)
    fields=dict(zip(keys,(int(s,16) for s in end.groups()))) if end else {}
    complete=bool(end and all(fields[k]==1 for k in keys[:3]) and fields['stage']==10 and fields['id']==0x100c0000 and
        fields['config']&15==1 and fields['hw']&0xffff==0x8a00 and fields['fw']&0xffff==0x8a00 and fields['xo_before']==fields['xo_after'] and
        [r['address'] for r in rows]==REGS and all((r['before']&m)==(r['after']&m) for r,m in zip(rows,MASKS)))
    return {'complete':complete,**fields,'registers':rows,'mcu_released':None if b'WiFi MCU:' in log else False,'firmware_loaded':None if b'WiFi firmware:' in log else False,'wifi_functional':False}
