import sys,struct
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from parse_wifi_wlan_rom import parse,KEYS
values=[1]*7+[7,0,2,1,0,0,0,0x8a00,0x8a00]
summary=b'WiFi WLAN ROM: '+b' '.join(k.encode()+b'='+hex(v).encode() for k,v in zip(KEYS,values))
rows=[]
for index in (0,1):
    packet=bytearray(36)
    struct.pack_into('<HH',packet,0,36,0xe000)
    struct.pack_into('<HHBB',packet,20,16,0xe000,2,index+1)
    struct.pack_into('<II',packet,28,0x80021000+index*4,0x8a00)
    rows.append(b'WiFi WLAN ROM reply: index='+hex(index).encode()+b' length=0x24 status=0x0 data: '+
                b' '.join(hex(v).encode() for v in packet))
log=b'\n'.join([summary]+rows)+b'\n'
assert parse(log)['complete']
for key in KEYS[:7]:
    assert not parse(log.replace(key.encode()+b'=0x1',key.encode()+b'=0x0',1))['complete']
assert not parse(log+summary)['complete']
assert not parse(log+rows[0])['complete']
assert not parse(b'\n'.join([summary,rows[1],rows[0]]))['complete']
for old,new in [(b'error=0x0',b'error=0xb'),(b'glo_after=0x0',b'glo_after=0xa'),
                (b'length=0x24',b'length=0x25'),(b'status=0x0',b'status=0x3'),
                (b'0x8a',b'0x89'),(b'data: 0x24',b'data: 0x100')]:
    assert not parse(log.replace(old,new,1))['complete'],(old,new)
for end in range(len(rows[1])):
    assert not parse(b'\n'.join([summary,rows[0],rows[1][:end]]))['complete']
print('PASS independent WLAN ROM log validation, malformed replies, truncation and cleanup evidence')
