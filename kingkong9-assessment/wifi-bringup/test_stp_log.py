from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from parse_wifi_stp import parse,crc16,replies
assert crc16(b'123456789')==0xbb3d
switch=[0x80,0x40,6,0,2,4,2,0,0,3,0,0]
payload=[2,4,6,0,0,4,0xdb,0x0e,0x68,1]
crc=crc16(payload);full=[0x80,0x40,10,0xca]+payload+[crc&255,crc>>8]
rx=switch+full
assert replies(rx,12)
for at in range(len(rx)):assert not replies(rx[:at],12)
for pos in (0,1,2,4,8,9,12,13,14,15,16,20,26,27):
    bad=rx.copy();bad[pos]^=1;assert not replies(bad,12),pos
def log(raw=rx,**overrides):
    f=dict(verified=1,stage=4,rx_count=len(raw),full_rx_offset=12,acks=1,duplicates=0);f.update(overrides)
    return ('WiFi STP: '+' '.join(f'{k}={v:#x}' for k,v in f.items())+'\nWiFi STP RX: '+' '.join(hex(v) for v in raw)+'\n').encode()
assert parse(log())['complete']
for key in ('verified','stage','rx_count','full_rx_offset','acks'):assert not parse(log(**{key:0}))['complete']
assert not parse(log().replace(b'WiFi STP RX:',b'LOST'))['complete']
print('STP raw evidence: valid handshake, all truncations, damaged frames and missing fields PASS')
