"""Generate an incomplete device package outside the active build's device directories."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'xnu-kernel-mtk-helio' / 'tools'))
from devicetree import from_dtb
from boards import soc_text

found = from_dtb((HERE / 'stock-analysis' / 'merged-stock.dtb').read_bytes())
draft = HERE / 'port-draft'
soc_dir = draft / 'soc'
device_dir = draft / 'devices' / 'kingkong9'
soc_dir.mkdir(parents=True, exist_ok=True)
device_dir.mkdir(parents=True, exist_ok=True)
prefix = ('# INCOMPLETE OFFLINE DRAFT: NOT A BOOTABLE PORT.\n'
          '# Source: CUBOT V33 stock DTB plus overlay, not the live bootloader DTB.\n'
          '# Missing required fields remain missing; no example-phone addresses are substituted.\n')
(soc_dir / 'mt6789.toml').write_text(prefix + soc_text('mt6789', found).replace(
    'MediaTek ... (MT6789)', 'MediaTek Helio G99 (MT6789), incomplete stock-derived data'), encoding='utf-8')
(device_dir / 'board.toml').write_text(prefix + '''name = "kingkong9"
description = "CUBOT KINGKONG 9 - incomplete offline draft"
soc = "mt6789"
features = []

# No [loader], [ramoops], or [display] section is enabled.
# Live reservations, load/stack/relocation safety, framebuffer and log layout
# must be established before these sections can be supplied.
''', encoding='utf-8')
notes = {
    'build_ready': False,
    'stock_firmware': 'CUBOT_KINGKONG_9_D071C_V33_20260618',
    'missing_from_upstream_importer': found['missing'],
    'additional_blockers': [
        'Only named blocks under identity-mapped buses are imported; other hardware is recorded in stock-analysis/hardware-inventory.json.',
        'Stock DTB does not establish the bootloader-added live memory map.',
        'Loader entry/stack must support a zero ARM64 text_offset.',
        'Existing MediaTek loader expects eMMC; this phone has UFS.',
        'System image needs a delivery method that does not write an additional partition.',
        'Mali Valhall and fitted display/touch hardware need their own validation.',
    ],
}
(draft / 'readiness.json').write_text(json.dumps(notes, indent=2) + '\n', encoding='utf-8')
print('Created incomplete, disabled device draft; no runnable loader configuration.')
