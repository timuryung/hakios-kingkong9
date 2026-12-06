"""Validate v4 packing against the actual stock image without writing a flash image."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'xnu-kernel-mtk-helio' / 'loader'))
import bootimg_v4

source = next((HERE.parent / 'stock-firmware' / 'extracted').rglob('boot.img'))
before = bootimg_v4.parse(source.read_bytes())
output = bootimg_v4.replace_kernel(source.read_bytes(), before['kernel'],
                                  partition_size=0x4000000, allow_unsigned=True)
after = bootimg_v4.parse(output)
assert before['kernel'] == after['kernel']
assert before['ramdisk'] == after['ramdisk']
assert not after['signature']
assert len(output) <= 0x4000000
report = {
    'test': 'Real stock v4 kernel/ramdisk repack in memory',
    'passed': True,
    'kernel_sha256': hashlib.sha256(after['kernel']).hexdigest(),
    'ramdisk_sha256': hashlib.sha256(after['ramdisk']).hexdigest(),
    'unsigned_output_bytes': len(output),
    'flash_image_written': False,
    'hardware_tested': False,
}
(HERE / 'stock-analysis' / 'packer-verification.json').write_text(
    json.dumps(report, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report, indent=2))
