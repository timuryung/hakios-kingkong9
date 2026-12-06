"""Inspect stock Android v4 images and extract DTBs locally; never accesses a phone."""
import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'stock-firmware' / 'extracted' / 'CUBOT_KINGKONG_9_D071C_V33_20260618132719'
OUT = Path(__file__).resolve().parent / 'stock-analysis'
OUT.mkdir(exist_ok=True)

def u32(data, offset, endian='<'):
    return struct.unpack_from(endian + 'I', data, offset)[0]

def align(value, page):
    return (value + page - 1) // page * page

def section(data, offset, size):
    if offset < 0 or size <= 0 or offset + size > len(data):
        raise ValueError(f'Invalid section: {offset=}, {size=}, file={len(data)}')
    return data[offset:offset + size]

report = {'source': str(SOURCE), 'warning': 'Stock data only; no runtime memory map or bootability established.', 'images': {}}
for name in ('boot.img', 'vendor_boot.img', 'dtbo.img'):
    data = (SOURCE / name).read_bytes()
    report['images'][name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

boot = (SOURCE / 'boot.img').read_bytes()
assert boot[:8] == b'ANDROID!' and u32(boot, 40) == 4
report['images']['boot.img'].update(header_version=4, kernel_size=u32(boot, 8), ramdisk_size=u32(boot, 12), header_size=u32(boot, 20))
kernel = section(boot, 4096, u32(boot, 8))
report['images']['boot.img']['kernel_prefix_hex'] = kernel[:16].hex()

vendor = (SOURCE / 'vendor_boot.img').read_bytes()
assert vendor[:8] == b'VNDRBOOT' and u32(vendor, 8) == 4
page = u32(vendor, 12)
assert 512 <= page <= 65536 and page & (page - 1) == 0
header_size, dtb_size = u32(vendor, 2096), u32(vendor, 2100)
dtb_offset = align(header_size, page) + align(u32(vendor, 24), page)
dtbs = section(vendor, dtb_offset, dtb_size)
report['images']['vendor_boot.img'].update(header_version=4, page_size=page, header_size=header_size, dtb_size=dtb_size, dtb_offset=dtb_offset, kernel_load_address=hex(u32(vendor, 16)), dtb_load_address=hex(struct.unpack_from('<Q', vendor, 2104)[0]))
if dtbs[:4] == bytes.fromhex('d7b7ab1e'):
    table = dtbs
    entry_size, count, entries_offset = (u32(table, p, '>') for p in (12, 16, 20))
    assert entry_size >= 32 and 0 < count < 4096
    dtbs = b''
    for i in range(count):
        entry = section(table, entries_offset + i * entry_size, entry_size)
        size, start = struct.unpack_from('>2I', entry)
        dtbs += section(table, start, size)
    report['images']['vendor_boot.img']['dtb_container'] = 'Android DT table'
offset = 0
base_files = []
while offset < len(dtbs):
    if not any(dtbs[offset:]):
        break
    assert dtbs[offset:offset + 4] == b'\xd0\x0d\xfe\xed', f'Non-DTB at {offset}'
    size = u32(dtbs, offset + 4, '>')
    assert size >= 40
    target = OUT / f'base-{len(base_files)}.dtb'
    target.write_bytes(section(dtbs, offset, size))
    base_files.append(target.name)
    offset += size
report['base_dtbs'] = base_files

overlay = (SOURCE / 'dtbo.img').read_bytes()
assert u32(overlay, 0, '>') == 0xd7b7ab1e
entry_size, count, entries_offset = (u32(overlay, p, '>') for p in (12, 16, 20))
assert entry_size >= 32 and count < 4096
overlays = []
for i in range(count):
    entry = section(overlay, entries_offset + i * entry_size, entry_size)
    size, start, board_id, rev = struct.unpack_from('>4I', entry)
    blob = section(overlay, start, size)
    assert blob[:4] == b'\xd0\x0d\xfe\xed'
    target = OUT / f'overlay-{i}.dtb'
    target.write_bytes(blob)
    overlays.append({'file': target.name, 'id': board_id, 'rev': rev, 'size': size})
report['overlays'] = overlays
(OUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report, indent=2))
