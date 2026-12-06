from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from parse_wifi_wlan_state import parse,OFFSETS
head='WiFi WLAN state: entered=0x1 owned=0x1 restored=0x1 idle=0x1 rings_empty=0x1 stage=0x4 before=0x1 after=0x1\n'
controls=''.join(f'WiFi WLAN control: offset={o:#x} value=0x0\n' for o in OFFSETS)
rings=''.join(f'WiFi WLAN ring: index={i:#x} words: 0x0 0x0 0x0 0x0\n' for i in range(20))
log=(head+controls+rings).encode()
assert parse(log)['complete'] and parse(log)['ready_for_dma']
for a,b in [(b'owned=0x1',b'owned=0x0'),(b'restored=0x1',b'restored=0x0'),
            (b'after=0x1',b'after=0x0'),(b'index=0x13',b'index=0x12'),
            (b'offset=0x4208',b'offset=0x4209'),(b'words: 0x0 0x0 0x0 0x0',b'words: 0x0 0x0 0x0')]:
    assert not parse(log.replace(a,b,1))['complete']
busy=log.replace(b'offset=0x4208 value=0x0',b'offset=0x4208 value=0x5')
foreign=log.replace(b'index=0x3 words: 0x0 0x0 0x0 0x0',b'index=0x3 words: 0x0 0x4 0x0 0x0')
for data in [busy,foreign]:assert parse(data)['complete'] and not parse(data)['ready_for_dma']
assert not parse(b'')['complete'] and not parse(log[:-20])['complete']
print('PASS WLAN raw snapshot: completeness, ownership, busy DMA, foreign rings and truncation')
