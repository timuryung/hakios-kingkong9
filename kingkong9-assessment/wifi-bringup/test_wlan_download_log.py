from pathlib import Path
import sys,struct
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from parse_wifi_wlan_download import parse,KEYS
values=[1,1,3,13824,683856,1,1,8,0,0x6c4b2e1d59415bf5,2,6,12,4,0]
summary=b'WiFi WLAN download: '+b' '.join(k.encode()+b'='+hex(v).encode() for k,v in zip(KEYS,values))
replies=[]
for index,sequence in enumerate([3,6,8,14]):
    packet=bytearray(32);struct.pack_into('<HH',packet,0,32,0xe000)
    struct.pack_into('<HHBB',packet,20,12,0xe000,1,sequence)
    replies.append(b'WiFi WLAN download reply: index='+hex(index).encode()+b' length=0x20 status=0x0 data: '+b' '.join(hex(v).encode() for v in packet))
log=b'\n'.join([summary]+replies)+b'\n';assert parse(log)['complete']
for key in ['entered','source_ok','started','ready']:
    assert not parse(log.replace(key.encode()+b'=0x1',key.encode()+b'=0x0',1))['complete']
for old,new in [(b'configured=0x3',b'configured=0x2'),(b'dma_bytes=0x3600',b'dma_bytes=0x3604'),
                (b'error=0x0',b'error=0x1'),(b'after=0x6',b'after=0x2'),(b'before=0x2',b'before=0x6'),
                (b'status=0x0',b'status=0x3'),(b'length=0x20',b'length=0x21'),
                (b'data: 0x20',b'data: 0x100')]:
    assert old in log and not parse(log.replace(old,new,1))['complete'],(old,new)
assert not parse(log+summary)['complete'];assert not parse(log+replies[0])['complete']
for end in range(len(replies[-1])):
    assert not parse(b'\n'.join([summary]+replies[:-1]+[replies[-1][:end]]))['complete']
print('PASS independent main WLAN download log validation and incomplete/failure rejection')
