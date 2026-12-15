"""Hash-pinned helper variants; experimental variants require separate native tests."""
import json
from pathlib import Path

CATALOG = Path(__file__).parent / 'profiles/kingkong9-v33/helpers.json'


def qualified(digest):
    records = json.loads(CATALOG.read_text())
    if digest not in records:
        raise ValueError('Unqualified helper image')
    record = records[digest]
    if (record['mode'] not in ('opengl', 'metal-apps', 'metal-compositor') or
            not 0 < record['bytes'] <= 15 << 20 or record['bytes'] % 4096):
        raise ValueError('Invalid helper profile')
    return record


def configure(cfg, record):
    """Keep a larger helper clear of the temporary framebuffer backup."""
    cfg['PROBE_UFS_BULK_BYTES'] = record['bytes']
    cfg['PROBE_UFS_BULK_HASH'] = record['fnv64']
    end = cfg['PROBE_UFS_BULK_DEST'] + record['bytes']
    cfg['PROBE_XNU_FB_BACKUP'] = max(cfg['PROBE_XNU_FB_BACKUP'], (end + 4096 + 16383) & ~16383)
    if (cfg['PROBE_UFS_BULK_LBA'] + record['bytes'] // 4096 > 1 << 32 or
            cfg['PROBE_XNU_FB_BACKUP'] + cfg['PROBE_XNU_FB_BYTES'] > cfg['XNU_PHYS_BASE'] + cfg['XNU_MEMORY_SIZE']):
        raise ValueError('Helper exceeds storage or memory bounds')


def verify(cfg, record, words, *, redraw='partial', refresh_hz=30):
    if cfg['PROBE_UFS_BULK_BYTES'] != record['bytes'] or cfg['PROBE_UFS_BULK_HASH'] != record['fnv64']:
        raise ValueError('Helper contents differ from loader configuration')
    if cfg['PROBE_XNU_FB_BACKUP'] < cfg['PROBE_UFS_BULK_DEST'] + record['bytes'] + 4096:
        raise ValueError('Helper overlaps framebuffer backup')
    if cfg['PROBE_XNU_FB_BACKUP'] + cfg['PROBE_XNU_FB_BYTES'] > cfg['XNU_PHYS_BASE'] + cfg['XNU_MEMORY_SIZE']:
        raise ValueError('Framebuffer backup exceeds reserved RAM')
    metal = [word for word in words if word.startswith(b'metal=')]
    if metal != ([b'metal=1'] if record['mode'] != 'opengl' else []):
        raise ValueError('Metal boot mode does not match helper')
    compositor = [word for word in words if word.startswith(b'camtl=')]
    if compositor != ([b'camtl=1'] if record['mode'] == 'metal-compositor' else []):
        raise ValueError('Metal compositor mode does not match qualified helper')
    if redraw not in ('partial', 'full-frame') or (redraw == 'full-frame' and record['mode'] != 'metal-compositor'):
        raise ValueError('Unsupported compositor redraw mode')
    dirty = [word for word in words if word.startswith(b'ca_dirty=')]
    if dirty != ([b'ca_dirty=0'] if redraw == 'full-frame' else []):
        raise ValueError('Compositor redraw mode differs from boot arguments')
    if (type(refresh_hz) is not int or refresh_hz not in (30, 60) or
            (refresh_hz == 60 and record['mode'] != 'metal-compositor')):
        raise ValueError('Unsupported frame pacing target')
    rates = [word for word in words if word.startswith(b'fb_hz=')]
    if rates != [f'fb_hz={refresh_hz}'.encode()]:
        raise ValueError('Frame pacing target differs from boot arguments')
