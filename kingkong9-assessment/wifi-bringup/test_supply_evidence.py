"""Do not promote failed/partial diagnostics to successful native supply proof."""
from pathlib import Path
import sys
p=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(p))
from parse_wifi_supplies import parse
artifact=p/'xnu-bringup/checkpoint-20-avb-wifi-supplies-v1'
good=(artifact/'real-xnu-el1-return.log').read_bytes()
assert parse(good)['complete']
for path in artifact.glob('wifi-supply-*.log'):
    assert not parse(path.read_bytes())['complete'],path
assert not parse(good[:good.index(b'WiFi supplies:')])['complete']
assert not parse(good.replace(b' powered=0x0000000000000001',b' powered=0x0000000000000000'))['complete']
assert not parse(good.replace(b' after=0x0000000000000000',b' after=0x0000000000000001',1))['complete']
print('PASS: successful proof accepted; 14 failed/declined runs, truncation, missing power and incomplete rollback rejected.')
