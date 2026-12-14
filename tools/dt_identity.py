"""KingKong 9 DT identity with narrowly scoped boot telemetry normalization.

Observed across normal reboots of the same V33/P3 device: bootprof timings,
fuel-gauge samples/last-shutdown time, the bootloader's MR diagnostic array, and the touchscreen
ADC sample vary. Register maps, DRAM type/ranks/sizes/frequencies, property
presence/shape, and all other properties remain part of the identity.
"""
import hashlib
import json
import re
import struct

BOOT_TIMINGS = frozenset(('gz_t', 'sec_os_t', 'tfa_t', 'bl2_ext_t', 'lk_t', 'logo_t', 'pl_t'))
GAUGE = '/soc/pwrap@10026000/mt6366/mtk_gauge'
DRAMC = '/soc/dramc@10230000'


def normalized(nodes):
    result = {path: dict(props) for path, props in nodes.items()}
    for path, fields in (('/bootprof', BOOT_TIMINGS), (GAUGE, ('fg_swocv_i', 'fg_swocv_v', 'shutdown_time'))):
        props = result.get(path, {})
        for field in fields:
            if len(props.get(field, b'')) == 4:
                props[field] = bytes(4)
    props = result.get(DRAMC, {})
    # Retain mr_cnt and the array's expected shape. This is diagnostic data;
    # no loader code consumes it or reprograms DRAM from these sampled values.
    if props.get('mr_cnt') == struct.pack('>I', 4) and len(props.get('mr', b'')) == 32:
        props['mr'] = bytes(32)
    chosen = result.get('/chosen', {})
    video = chosen.get('atag,videolfb', b'')
    # V33 packs LE fb_base:u64, found:u32, measured_fps_x100:u32,
    # vram_bytes:u32, then the panel name. Retain everything except small
    # measurement variation around this target's 120 Hz mode.
    if len(video) == 64 and 11500 <= struct.unpack_from('<I', video, 12)[0] <= 12500:
        chosen['atag,videolfb'] = video[:12] + struct.pack('<I', 12000) + video[16:]
    if 'bootargs' in chosen:
        chosen['bootargs'] = re.sub(rb'(?<!\S)gftk_cts_auxadc_voltage=[0-9]+(?=\s|\x00|$)',
                                   b'gftk_cts_auxadc_voltage=0', chosen['bootargs'])
    return result


def encode(nodes):
    return {path: {key: value.hex() for key, value in sorted(props.items())}
            for path, props in sorted(nodes.items())}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def hardware_hash(nodes):
    static = {path: props for path, props in normalized(nodes).items()
              if path not in ('/chosen', '/memory', '/reserved-memory') and
              not path.startswith(('/chosen/', '/reserved-memory/'))}
    return digest(encode(static))


def runtime_hash(data, parse):
    """Bind all DT nodes plus the separate FDT reservation table across boots."""
    if len(data) < 40 or data[:4] != b'\xd0\x0d\xfe\xed' or struct.unpack_from('>I', data, 4)[0] != len(data):
        raise ValueError('Invalid runtime FDT')
    at = struct.unpack_from('>I', data, 16)[0]
    if at < 40 or at % 8:
        raise ValueError('Invalid FDT reservation table offset')
    reservations = []
    while True:
        if at + 16 > len(data):
            raise ValueError('Truncated FDT reservation table')
        address, size = struct.unpack_from('>QQ', data, at); at += 16
        if address == size == 0:
            break
        reservations.append((address, size))
    return digest({'nodes': encode(normalized(dict(parse(data)))), 'reservations': reservations})
