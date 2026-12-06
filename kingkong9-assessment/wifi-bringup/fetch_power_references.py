"""Save vendor clock/reset/power definitions and URL/hash provenance."""
import concurrent.futures,hashlib,json,urllib.request
from pathlib import Path
p=Path(__file__).resolve().parent/'reference-mt6789'
base='https://raw.githubusercontent.com/MotorolaMobilityLLC/kernel-mtk/android-13-release-ttt/'
paths=['drivers/misc/mediatek/clkbuf/src/'+n for n in ('mtk-clkbuf-ctl.c','mtk-clkbuf-hw.c','mtk-clkbuf-pmic.c','mtk_clkbuf_common.h','mtk_clkbuf_hw.h')]
paths+=['drivers/clk/mediatek/clk-mt6789-bus.c','drivers/soc/mediatek/mtk-scpsys.h','drivers/soc/mediatek/mtk-scpsys.c']
paths+=['drivers/misc/mediatek/clkbuf/v1/'+n for n in ('src/mtk-clkbuf-dcxo-6366.c','inc/mtk-clkbuf-dcxo-6366.h','src/mtk-clkbuf-dcxo.c','src/mtk-clkbuf-pmif.c','inc/mtk-clkbuf-pmif.h')]
paths+=['drivers/soc/mediatek/scpsys.h']
def fetch(path):
    data=urllib.request.urlopen(base+path,timeout=30).read()
    name=Path(path).name;(p/name).write_bytes(data)
    return dict(file=name,url=base+path,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(fetch,paths))
(p/'power-sources.json').write_text(json.dumps(results,indent=2)+'\n')
print('Saved',len(results),'power/clock references.')
