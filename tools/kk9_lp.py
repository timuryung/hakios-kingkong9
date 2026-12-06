"""Strict KingKong 9 V33 LP planning and recoverable metadata transactions.

Original implementation, MIT, Timurara 2026. Format reference: AOSP liblp
metadata_format.h. Unsupported formats/flags/layouts are rejected, not guessed.
No device I/O in this module.
"""
import hashlib
import re
import struct

MAXIMUM, SLOTS, PREFIX = 65536, 3, 405504
SUPER_BYTES = 9663676416
ALIGN = 1 << 20
ANDROID_PARTS = ('odm_dlkm', 'product', 'system', 'system_ext', 'vendor', 'vendor_dlkm')


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def name(raw):
    text = raw.split(b'\0', 1)[0]
    need(bool(re.fullmatch(rb'[a-zA-Z0-9_]+', text)) and raw == text.ljust(len(raw), b'\0'), 'Invalid LP name')
    return text.decode('ascii')


def geometry(prefix):
    need(len(prefix) in (PREFIX, ALIGN), 'Unsupported metadata capture length')
    a, b = prefix[4096:8192], prefix[8192:12288]
    need(a == b, 'Geometry copies disagree')
    need(struct.unpack_from('<II', a) == (0x616c4467, 52), 'Unsupported geometry')
    check = bytearray(a[:52]); check[8:40] = bytes(32)
    need(hashlib.sha256(check).digest() == a[8:40], 'Geometry checksum')
    need(struct.unpack_from('<III', a, 40) == (MAXIMUM, SLOTS, 4096), 'Untested geometry')


def parse(data):
    need(len(data) == MAXIMUM, 'Truncated LP copy')
    need(struct.unpack_from('<IHHI', data) == (0x414c5030, 10, 2, 256), 'Unsupported metadata version')
    header = bytearray(data[:256]); header[12:44] = bytes(32)
    need(hashlib.sha256(header).digest() == data[12:44], 'Metadata header checksum')
    need(struct.unpack_from('<I', data, 128)[0] == 1 and not any(data[132:256]),
         'Expected V33 Virtual A/B flag with zero reserved bytes')
    table_size = struct.unpack_from('<I', data, 44)[0]
    need(256 + table_size <= MAXIMUM, 'Table size exceeds metadata copy')
    tables = data[256:256 + table_size]
    need(hashlib.sha256(tables).digest() == data[48:80], 'Metadata tables checksum')
    desc = [struct.unpack_from('<III', data, at) for at in (80, 92, 104, 116)]
    cursor = 0
    records = []
    for (offset, count, width), expected in zip(desc, (52, 24, 48, 64)):
        need(width == expected and offset == cursor and offset + count * width <= table_size,
             'Overlapping, sparse or unsupported LP table descriptors')
        records.append(tables[offset:offset + count * width]); cursor += count * width
    need(cursor == table_size, 'Unaccounted metadata table bytes')
    need(desc[3][1] == 1, 'Multiple LP backing devices unsupported')
    first, alignment, alignment_offset, capacity, disk, flags = struct.unpack('<QIIQ36sI', records[3])
    need(capacity == SUPER_BYTES and name(disk) == 'super' and first == 2048 and flags == 0,
         'Unexpected super backing device')
    need(alignment in (0, ALIGN) and alignment_offset == 0, 'Unsupported extent alignment')
    groups = []
    for at in range(0, len(records[2]), 48):
        label, flags, limit = struct.unpack_from('<36sIQ', records[2], at)
        need(flags == 0, 'Unsupported group flags')
        groups.append((name(label), limit))
    need(len({g[0] for g in groups}) == len(groups), 'Duplicate LP groups')
    extents = [struct.unpack_from('<QIQI', records[1], at) for at in range(0, len(records[1]), 24)]
    parts, occupied, used = {}, [], set()
    group_bytes = [0] * len(groups)
    for at in range(0, len(records[0]), 52):
        label, attr, index, count, group = struct.unpack_from('<36sIIII', records[0], at)
        label = name(label)
        need(label not in parts and attr == 1 and group < len(groups) and index + count <= len(extents),
             'Duplicate/unsupported partition or invalid extent index')
        selected = extents[index:index + count]
        need(not used.intersection(range(index, index + count)), 'Shared extent records inside one metadata map')
        used.update(range(index, index + count))
        for sectors, kind, start, source in selected:
            need(sectors > 0 and kind == source == 0 and start >= first and (start + sectors) * 512 <= capacity,
                 'Extent out of bounds or unsupported mapping')
            need(start % 8 == sectors % 8 == 0, 'Unaligned extent')
            occupied.append((start, start + sectors))
        size = sum(e[0] * 512 for e in selected)
        group_bytes[group] += size
        parts[label] = {'attributes': attr, 'extents': selected, 'bytes': size, 'group': groups[group][0]}
    need(used == set(range(len(extents))), 'Orphan extent records')
    for (_, maximum), size in zip(groups, group_bytes):
        need(maximum == 0 or size <= maximum, 'Partition group exceeds capacity')
    occupied.sort()
    need(all(a[1] <= b[0] for a, b in zip(occupied, occupied[1:])), 'Overlapping extents within slot')
    return {'parts': parts, 'records': records, 'descriptors': desc, 'capacity': capacity, 'groups': groups}


def copies(prefix):
    geometry(prefix)
    result = [prefix[12288 + i * MAXIMUM:12288 + (i + 1) * MAXIMUM] for i in range(6)]
    for raw in result:
        parse(raw)
    need(all(result[i] == result[i + 3] for i in range(3)), 'Primary/backup LP copies disagree')
    return result


def rebuild(raw, records, counts):
    header = bytearray(raw[:256]); table = b''.join(records)
    need(256 + len(table) <= MAXIMUM, 'No metadata table space')
    cursor = 0
    for pos, record, count, width in zip((80, 92, 104, 116), records, counts, (52, 24, 48, 64)):
        struct.pack_into('<III', header, pos, cursor, count, width); cursor += len(record)
    struct.pack_into('<I', header, 44, len(table))
    header[48:80] = hashlib.sha256(table).digest()
    header[12:44] = bytes(32); header[12:44] = hashlib.sha256(header).digest()
    result = bytes(header) + table + bytes(MAXIMUM - 256 - len(table))
    parse(result)
    return result


def swap(label):
    if label.endswith('_a'):
        return label[:-2] + '_b'
    if label.endswith('_b'):
        return label[:-2] + '_a'
    need(label == 'default', 'Unexpected factory partition/group name')
    return label


def fallback(prefix):
    """Keep an existing complete B map, or repair the measured factory pattern.

Changes only B's primary/backup metadata. B shares A's read-only system bytes.
Boot image verification and actual A/B boot tests are separate mandatory gates.
"""
    raw = copies(prefix)
    a, b = parse(raw[0])['parts'], parse(raw[1])['parts']
    need(all(a.get(n + '_a', {}).get('bytes', 0) > 0 for n in ANDROID_PARTS), 'Android A mappings incomplete')
    if all(b.get(n + '_b', {}).get('bytes', 0) > 0 for n in ANDROID_PARTS):
        return prefix, False
    need(all(x == raw[0] for x in raw), 'Unrecognized incomplete B layout; manual stock recovery needed')
    need(set(a) == {n + s for n in ANDROID_PARTS for s in ('_a', '_b')}, 'Unexpected factory partitions')
    parsed = parse(raw[0]); records = list(parsed['records'])
    for index, width in ((0, 52), (2, 48)):
        table = bytearray(records[index])
        for pos in range(0, len(table), width):
            label = swap(name(table[pos:pos + 36])).encode()
            table[pos:pos + 36] = label.ljust(36, b'\0')
        records[index] = bytes(table)
    updated = rebuild(raw[0], records, [x[1] for x in parsed['descriptors']])
    new_parts = parse(updated)['parts']
    for label, part in a.items():
        expected = dict(part, group=swap(part['group']))
        need(new_parts[swap(label)] == expected, 'Fallback repair changed data mappings')
    result = bytearray(prefix)
    for i in (1, 4):
        result[12288 + i * MAXIMUM:12288 + (i + 1) * MAXIMUM] = updated
    return bytes(result), True


def allocation(prefix, bundle_bytes):
    need(isinstance(bundle_bytes, int) and 0 < bundle_bytes <= SUPER_BYTES and bundle_bytes % ALIGN == 0,
         'Bundle size must be positive and MiB-aligned')
    raw = copies(prefix)
    all_parts = [parse(x)['parts'] for x in raw]
    need(all('darwin' not in p for p in all_parts), 'Existing Darwin allocation; do not reinstall blindly')
    end = max((start + sectors) * 512 for p in all_parts for v in p.values()
              for sectors, kind, start, source in v['extents'])
    start = (end + ALIGN - 1) // ALIGN * ALIGN
    need(start + bundle_bytes <= SUPER_BYTES, 'Insufficient unused super tail; Android will not be shrunk')
    result = bytearray(prefix)
    for i, before in enumerate(raw):
        parsed = parse(before); records = parsed['records']; counts = [d[1] for d in parsed['descriptors']]
        changed = [records[0] + struct.pack('<36sIIII', b'darwin', 1, counts[1], 1, counts[2]),
                   records[1] + struct.pack('<QIQI', bundle_bytes // 512, 0, start // 512, 0),
                   records[2] + struct.pack('<36sIQ', b'darwin', 0, bundle_bytes), records[3]]
        updated = rebuild(before, changed, [counts[0] + 1, counts[1] + 1, counts[2] + 1, counts[3]])
        parts = parse(updated)['parts']
        need({k: v for k, v in parts.items() if k != 'darwin'} == parsed['parts'], 'Android mappings changed')
        result[12288 + i * MAXIMUM:12288 + (i + 1) * MAXIMUM] = updated
    return bytes(result), start


def compatible(current, before, after, pending=None):
    need(len(current) == len(before) == len(after), 'Metadata length changed')
    known = bytearray(before)
    for i in range(6):
        at = 12288 + i * MAXIMUM; end = at + MAXIMUM
        chunk = current[at:end]
        if chunk not in (before[at:end], after[at:end]):
            need(i == pending and all(c == a or c == b for c, a, b in zip(chunk, before[at:end], after[at:end])),
                 'Foreign metadata change, including outside the known old/new bytes of a pending copy')
        known[at:end] = chunk
    need(bytes(known) == current, 'Change outside journaled metadata regions')


def transact(read, write, save, before, after, pending=None, rollback=False):
    """Callbacks provide live reads, bounded writes, and durable journal saves.

Only rollback accepts a torn copy, and only at the saved in-flight index.
An old or new valid counterpart must remain before repairing a torn copy.
"""
    target = before if rollback else after
    current = read()
    compatible(current, before, after, pending if rollback else None)
    if pending is not None:
        need(rollback and type(pending) is int and 0 <= pending < 6, 'Resume requires rollback of pending metadata')
        partner = (pending + 3) % 6; at = 12288 + partner * MAXIMUM
        need(current[at:at + MAXIMUM] in (before[at:at + MAXIMUM], after[at:at + MAXIMUM]),
             'Both metadata copies damaged; stop for manual recovery')
    order = [3, 4, 5, 0, 1, 2]
    if pending is not None:
        order.remove(pending); order.insert(0, pending)
    for i in order:
        at = 12288 + i * MAXIMUM; end = at + MAXIMUM
        current = read(); compatible(current, before, after, pending if rollback else None)
        data = target[at:end]
        if current[at:end] == data:
            continue
        save({'pending_copy': i, 'phase': 'rolling-back' if rollback else 'publishing'})
        write(at, data)
        expected = bytearray(current); expected[at:end] = data
        need(read() == bytes(expected), 'Metadata write readback failed; use journaled rollback')
        if pending == i:
            pending = None
        save({'pending_copy': None, 'phase': 'rolling-back' if rollback else 'publishing'})
    need(read() == target, 'Final metadata readback failed')
    save({'pending_copy': None, 'phase': 'rolled-back' if rollback else 'published'})
