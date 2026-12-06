"""Extract an embedded stock kernel config, if present, for offline boot-path analysis."""
import gzip
from pathlib import Path
import struct

HERE = Path(__file__).resolve().parent
source = next((HERE.parent / 'stock-firmware' / 'extracted').rglob('boot.img'))
boot = source.read_bytes()
assert boot[:8] == b'ANDROID!' and struct.unpack_from('<I', boot, 40)[0] == 4
kernel = gzip.decompress(boot[4096:4096 + struct.unpack_from('<I', boot, 8)[0]])
start = kernel.find(b'IKCFG_ST')
end = kernel.find(b'IKCFG_ED', start + 8) if start >= 0 else -1
if start < 0 or end < 0:
    print('No embedded IKCONFIG found; kexec support is not established.')
else:
    config = gzip.decompress(kernel[start + 8:end]).decode('utf-8')
    (HERE / 'stock-analysis' / 'stock-kernel.config').write_text(config, encoding='utf-8')
    for line in config.splitlines():
        if any(name in line for name in ('CONFIG_KEXEC', 'CONFIG_KPROBES', 'CONFIG_MODULES',
                                          'CONFIG_IKCONFIG', 'CONFIG_PSTORE', 'CONFIG_SECURITY_LOCKDOWN')):
            print(line)
