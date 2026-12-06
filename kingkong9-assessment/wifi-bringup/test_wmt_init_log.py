from pathlib import Path
import json,sys
p=Path(__file__).resolve().parent;sys.path.insert(0,str(p.parent))
from parse_wifi_init import parse
from parse_wifi_stp import crc16
plan=json.loads((p/'wmt-init-plan.json').read_text())
def log():
    lines=['WiFi INIT: complete=0x1 completed=0xa stage=0xa error=0x0 rx_count=0x80']
    for i,step in enumerate(plan['steps']):
        data=list(bytes.fromhex(step['reply_prefix']));seq=(i+1)&7
        h=[0x80|(seq<<3)|seq,0x40,len(data)];h.append(sum(h)&255)
        word=sum(b<<(8*n) for n,b in enumerate(h))
        lines.append(f'WiFi INIT step: index={i:#x} sent=0x1 replied=0x1 length={len(data):#x} header={word:#x} crc={crc16(data):#x} data: '+' '.join(hex(v) for v in data))
    return ('\n'.join(lines)+'\n').encode()
good=log();assert parse(good,plan)['verified']
for field,value in ((b'complete=0x1',b'complete=0x0'),(b'completed=0xa',b'completed=0x9'),
    (b'error=0x0',b'error=0x1'),(b'sent=0x1',b'sent=0x0'),(b'replied=0x1',b'replied=0x0'),
    (b'length=0x5',b'length=0x6'),(b'index=0x9',b'index=0x8')):
    assert not parse(good.replace(field,value,1),plan)['verified']
for row in good.splitlines()[1:]:assert not parse(good.replace(row+b'\n',b''),plan)['verified']
for key in (b'header=',b'crc='):
    at=good.index(key)+len(key);end=good.index(b' ',at)
    assert not parse(good[:at]+b'0x0'+good[end:],plan)['verified']
print('WMT init evidence: all replies, CRC/header validation, missing steps and failed status rejection PASS')
def with_calibration(data):
    h=[0xb6,0x40|(len(data)>>8),len(data)&255];h.append(sum(h)&255)
    word=sum(b<<(8*n) for n,b in enumerate(h))
    row=f'WiFi INIT step: index=0x5 sent=0x1 replied=0x1 length={len(data):#x} header={word:#x} crc={crc16(data):#x} data: '+' '.join(hex(v) for v in data)
    return b'\n'.join(row.encode() if line.startswith(b'WiFi INIT step: index=0x5 ') else line for line in good.split(b'\n'))
large=[2,20,0x2a,2,0,1]+[i&255 for i in range(6,558)]
assert parse(with_calibration(large),plan)['verified']
for at in (2,4,5):
    bad=large.copy();bad[at]^=1
    assert not parse(with_calibration(bad),plan)['verified']
overflow=[2,20,0x7d,2,0,1]+[0]*635
assert len(overflow)==641 and not parse(with_calibration(overflow),plan)['verified']
print('Extended calibration evidence: full558-byte CRC, inner length/status/opcode and641-byte rejection PASS')
