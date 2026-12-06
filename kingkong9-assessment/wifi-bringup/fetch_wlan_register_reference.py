from pathlib import Path
import concurrent.futures,hashlib,json,urllib.request
p=Path(__file__).resolve().parent/'reference-mt6789'
repo='xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_wlan_core_gen4m'
commit='d9ebd8015bffce87b345dc1c4858ab25c79178c0'
paths=['include/nic/connac_reg.h','include/nic/mt66xx_reg.h','os/linux/hif/common/include/hif_pdma.h',
       'include/chips/cmm_asic_connac.h','include/chips/connac.h']
def fetch(path):
    url=f'https://raw.githubusercontent.com/{repo}/{commit}/{path}'
    data=urllib.request.urlopen(url,timeout=30).read();name='wlan-'+Path(path).name
    (p/name).write_bytes(data)
    return dict(url=url,file=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(fetch,paths))
(p/'wlan-register-sources.json').write_text(json.dumps(rows,indent=2)+'\n')
print('Saved',len(rows),'pinned WLAN register references.')
