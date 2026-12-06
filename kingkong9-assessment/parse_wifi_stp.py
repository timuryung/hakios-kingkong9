"""Validate raw mandatory/full-mode replies independently of the native codec."""
import re
def crc16(data):
    crc=0
    for byte in data:
        crc^=byte
        for _ in range(8):crc=(crc>>1)^(0xa001 if crc&1 else 0)
    return crc
def replies(rx,split):
    if not 12<=split<=len(rx):return False
    # The mode-switch reply is mandatory mode: no header sum/CRC negotiated.
    expected=[0x80,0x40,6,0,2,4,2,0,0,3,0,0]
    if rx[split-12:split]!=expected:return False
    pos=split;seq=0;found=False
    while pos<len(rx):
        if rx[pos]&0xc0!=0x80:pos+=1;continue
        if pos+4>len(rx):return False
        h=rx[pos:pos+4];pos+=4
        n=((h[1]&15)<<8)|h[2]
        if h[3]!=sum(h[:3])&255 or n>64:return False
        if not n:continue
        if pos+n+2>len(rx):return False
        payload=rx[pos:pos+n];actual=rx[pos+n]|rx[pos+n+1]<<8;pos+=n+2
        if actual!=crc16(payload):return False
        got=(h[0]>>3)&7
        if got==(seq-1)&7:continue
        if got!=seq:return False
        seq=(seq+1)&7
        if (h[1]>>4)&7==4 and h[0]&7==0 and payload==[2,4,6,0,0,4,0xdb,0x0e,0x68,1]:found=True
    return found
def parse(log):
    keys=['verified','stage','rx_count','full_rx_offset','acks','duplicates']
    m=re.search(b'WiFi STP: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in keys),log)
    fields=dict(zip(keys,(int(v,16) for v in m.groups()))) if m else {}
    line=re.search(rb'WiFi STP RX:([^\r\n]*)',log)
    rx=[int(x,16) for x in re.findall(rb'0x[0-9a-f]+',line[1])] if line else []
    complete=bool(m and fields['verified']==1 and fields['stage']==4 and fields['acks']>=1 and
        fields['rx_count']==len(rx)<=128 and all(x<256 for x in rx) and replies(rx,fields['full_rx_offset']))
    return dict(complete=complete,**fields,rx=rx,wifi_functional=False,radio_function_enabled=False)
