"""Reject incomplete/corrupted diagnostic evidence, independent of C parser."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from parse_wifi_btif import parse,has_reply,OFFSETS
frame=[0x80,0x40,10,0,2,4,6,0,0,4,0x11,0,0,0,0,0]
assert has_reply(frame)
assert has_reply([0x55,0x80,0,0,0]+frame)
alternate=frame.copy();alternate[0]=0x87;alternate[3]=0xd1
assert has_reply(alternate)
for at in range(len(frame)):
    assert not has_reply(frame[:at])
for pos,val in ((1,0),(2,65),(4,1),(8,1),(10,0xdb)):
    bad=frame.copy();bad[pos]=val;assert not has_reply(bad)
def log(rx=frame,**overrides):
    values=dict(prepared=1,sent=1,reply=1,restored=1,stage=5,rx_count=len(rx),clock_before=0x80012345,clock_after=0x80012345,lsr=0x41)
    values.update(overrides)
    return ('\n'.join(f'WiFi BTIF state: offset={a:#x} before=0x0 after=0x0' for a in OFFSETS)+'\n'+
            'WiFi BTIF: '+' '.join(f'{k}={v:#x}' for k,v in values.items())+'\nWiFi BTIF RX: '+' '.join(hex(b) for b in rx)+'\n').encode()
assert parse(log())['complete']
assert parse(log(clock_before=0,clock_after=0))['complete']
assert parse(log(clock_before=0x12345,clock_after=0x12345))['complete']
assert not parse(log(clock_before=0x12345,clock_after=0x80012345))['complete']
for key in ('prepared','sent','reply','restored','stage','rx_count','clock_after'):
    assert not parse(log(**{key:0}))['complete']
assert not parse(log().replace(b'after=0x0',b'after=0x1',1))['complete']
assert not parse(log().replace(b'WiFi BTIF state: offset=0xc',b'MISSING'))['complete']
assert not parse(log(rx=frame[:7]))['complete']
print('BTIF evidence parser: complete replies, fragmented/invalid frames, missing fields and failed rollback checks passed.')
