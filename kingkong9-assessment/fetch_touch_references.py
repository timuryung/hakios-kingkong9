"""Fetch public OEM source references only; do not execute downloaded code."""
import concurrent.futures,hashlib,json,urllib.request
from pathlib import Path
P=Path(__file__).resolve().parent/'touch-bringup/reference';P.mkdir(exist_ok=True)
base='https://raw.githubusercontent.com/MotorolaMobilityLLC/kernel-mtk/android-13-release-ttt/'
paths=['drivers/pinctrl/mediatek/pinctrl-mtk-mt6789.h','drivers/pinctrl/mediatek/pinctrl-mt6789.c',
       'drivers/input/touchscreen/focaltech_touch/focaltech_core.c',
       'drivers/input/touchscreen/focaltech_touch/focaltech_core.h']
def fetch(path):
    url=base+path
    try:
        data=urllib.request.urlopen(url,timeout=25).read()
        name=Path(path).name;(P/name).write_bytes(data)
        record={'url':url,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
        (P/(name+'.source.json')).write_text(json.dumps(record,indent=2)+'\n')
        return record
    except Exception as exc:return {'url':url,'error':str(exc)}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    for result in pool.map(fetch,paths):print(json.dumps(result),flush=True)
