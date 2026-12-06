from pathlib import Path
import concurrent.futures,hashlib,json,urllib.request
p=Path(__file__).resolve().parent/'reference-mt6789'
repo='xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_wlan_core_gen4m'
commit='d9ebd8015bffce87b345dc1c4858ab25c79178c0'
tree=json.loads(urllib.request.urlopen(f'https://api.github.com/repos/{repo}/git/trees/{commit}?recursive=1',timeout=30).read())
wanted={'nic_rxd_v1.c','nic_rxd_v1.h','nic_rx.h','nic_txd_v1.h','nic_tx.h'}
paths=[item['path'] for item in tree['tree'] if item['type']=='blob' and Path(item['path']).name in wanted]
assert {Path(path).name for path in paths}==wanted
def fetch(path):
    url=f'https://raw.githubusercontent.com/{repo}/{commit}/{path}'
    data=urllib.request.urlopen(url,timeout=30).read();name='wlan-'+Path(path).name
    (p/name).write_bytes(data)
    return dict(url=url,file=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(fetch,paths))
(p/'wlan-descriptor-sources.json').write_text(json.dumps(rows,indent=2)+'\n')
print('Saved',len(rows),'pinned WLAN descriptor references.')
