"""Save MediaTek BTIF register/PIO definitions; no device interaction."""
import concurrent.futures,hashlib,json,urllib.request
from pathlib import Path
p=Path(__file__).resolve().parent/'reference-mt6789'
base='https://raw.githubusercontent.com/MotorolaMobilityLLC/kernel-mtk/android-13-release-ttt/drivers/misc/mediatek/btif/common/'
paths=['btif_plat.c','mtk_btif.c','plat_inc/btif_priv.h','plat_inc/btif_pub.h','plat_inc/plat_common.h']
def fetch(path):
    data=urllib.request.urlopen(base+path,timeout=30).read();name=Path(path).name;(p/name).write_bytes(data)
    return dict(url=base+path,file=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(fetch,paths))
(p/'btif-sources.json').write_text(json.dumps(results,indent=2)+'\n')
print('Saved',len(results),'BTIF references.')
