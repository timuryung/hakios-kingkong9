import re
from parse_wifi_stp import crc16
def parse(log,plan):
    keys=['complete','completed','stage','error','rx_count']
    m=re.search(b'WiFi INIT: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in keys),log)
    fields=dict(zip(keys,(int(v,16) for v in m.groups()))) if m else {}
    rows=[]
    pattern=rb'WiFi INIT step: index=(0x[0-9a-f]+) sent=(0x[0-9a-f]+) replied=(0x[0-9a-f]+) length=(0x[0-9a-f]+) header=(0x[0-9a-f]+) crc=(0x[0-9a-f]+) data:([^\r\n]*)'
    for item in re.findall(pattern,log):
        row=dict(zip(('index','sent','replied','length','header','crc'),(int(v,16) for v in item[:6])))
        row['data']=[int(v,16) for v in re.findall(rb'0x[0-9a-f]+',item[6])];rows.append(row)
    valid=bool(m and fields['complete']==1 and fields['completed']==fields['stage']==10 and fields['error']==0 and 0<fields['rx_count']<=4096 and [r['index'] for r in rows]==list(range(10)))
    for i,(row,step) in enumerate(zip(rows,plan['steps'])):
        prefix=list(bytes.fromhex(step['reply_prefix']));data=row['data'];h=[(row['header']>>(8*n))&255 for n in range(4)]
        calibration=bool(step.get('radio_calibration'))
        payload_ok=(6<=len(data)<=640 and data[:2]==[2,0x14] and data[4:6]==[0,1] and data[2]+(data[3]<<8)+4==len(data)) if calibration else len(data)<=64 and data[:len(prefix)]==prefix
        valid=valid and row['sent']==row['replied']==1 and row['length']==len(data) and payload_ok and all(v<256 for v in data)
        valid=valid and h[0]&0xc0==0x80 and h[0]&7==(i+1)&7 and h[1]&0xf0==0x40 and ((h[1]&15)<<8|h[2])==len(data) and h[3]==sum(h[:3])&255 and crc16(data)==row['crc']
    fail=re.search(rb'WiFi INIT failure: header=(0x[0-9a-f]+) length=(0x[0-9a-f]+) at=(0x[0-9a-f]+)',log)
    raw=re.search(rb'WiFi INIT raw:([^\r\n]*)',log)
    return dict(verified=bool(valid),**fields,steps=rows,
        failure=dict(zip(('header','length','at'),(int(v,16) for v in fail.groups()))) if fail else None,
        raw=[int(v,16) for v in re.findall(rb'0x[0-9a-f]+',raw[1])] if raw else [],
        radio_calibration_sent=bool(len(rows)>5 and rows[5]['sent']),wlan_started=False,wifi_functional=False)
