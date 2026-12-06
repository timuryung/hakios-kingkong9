"""Count only all-three-image readback plus complete rollback as a pass."""
import re
def parse(log,cfg):
    m=re.search(rb'WiFi firmware: source_ok=(0x[0-9a-f]+) backed_up=(0x[0-9a-f]+) loaded=(0x[0-9a-f]+) restored=(0x[0-9a-f]+) hash=(0x[0-9a-f]+) hash=(0x[0-9a-f]+) hash=(0x[0-9a-f]+)',log)
    values=[int(v,16) for v in m.groups()] if m else []
    expected=[cfg[f'PROBE_WIFI_FW{n}_HASH'] for n in range(3)]
    return {'complete':values==[3,3,3,1,*expected],'values':values,'expected_readback_hashes':expected,
            'firmware_left_installed':False,'firmware_executed':None if b'WiFi MCU:' in log else False,'wifi_functional':False}
