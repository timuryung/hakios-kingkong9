"""Save primary MT6789 GPU sources with content hashes; never accesses the phone."""
import hashlib, json, urllib.request
from pathlib import Path

out = Path(__file__).resolve().parent / 'reference-mt6789'
out.mkdir(exist_ok=True)
base = 'https://raw.githubusercontent.com/MotorolaMobilityLLC/kernel-mtk/android-13-release-ttt/'
paths = [
    'drivers/gpu/mediatek/gpufreq/v2/gpufreq_mt6789.c',
    'drivers/gpu/mediatek/gpufreq/v2/include/gpufreq_mt6789.h',
    'drivers/soc/mediatek/mtk-scpsys-mt6789.c',
    'drivers/clk/mediatek/clk-mt6789-mfgcfg.c',
    'drivers/clk/mediatek/clk-mt6789.c',
    'drivers/regulator/mt6358-regulator.c',
    'include/linux/mfd/mt6358/registers.h',
]
manifest = []
for path in paths:
    url = base + path
    with urllib.request.urlopen(url, timeout=45) as response:
        data = response.read()
    name = path.rsplit('/', 1)[-1]
    (out / name).write_bytes(data)
    manifest.append({'url': url, 'file': name, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)})
(out / 'sources.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps(manifest, indent=2))
