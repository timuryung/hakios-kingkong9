"""Save unmodified MT6789 vendor connectivity references and their hashes."""
from pathlib import Path
import concurrent.futures,hashlib,json,urllib.request
out=Path(__file__).resolve().parent/'reference-mt6789'
out.mkdir(exist_ok=True)
base='https://raw.githubusercontent.com/xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_common/vic/common_main/platform/'
paths=['mt6789.c','include/mt6789.h','mt6789_pos_gen.c','include/mt6789_pos_gen.h']
def fetch(path):
    url=base+path
    req=urllib.request.Request(url,headers={'User-Agent':'Kingkong9-port-reference'})
    data=urllib.request.urlopen(req,timeout=30).read()
    name=Path(path).name
    assert data and b'<html' not in data[:100].lower()
    (out/name).write_bytes(data)
    return {'url':url,'file':name,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    results=list(pool.map(fetch,paths))
(out/'sources.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results,indent=2))
