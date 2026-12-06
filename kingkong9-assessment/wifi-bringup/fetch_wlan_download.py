from pathlib import Path
import urllib.request,hashlib,json,concurrent.futures
p=Path(__file__).resolve().parent/'reference-mt6789'
base='https://raw.githubusercontent.com/xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_wlan_core_gen4m/d9ebd8015bffce87b345dc1c4858ab25c79178c0/'
paths=['chips/common/cmm_asic_connac.c','chips/common/fw_dl.c','include/chips/fw_dl.h',
       'os/linux/hif/common/hal_pdma.c','os/linux/hif/common/kal_pdma.c','include/nic_init_cmd_event.h','include/nic_cmd_event.h']
def fetch(path):
    url=base+path;data=urllib.request.urlopen(url,timeout=30).read()
    name='wlan-'+Path(path).name;(p/name).write_bytes(data)
    return dict(file=name,url=url,bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(fetch,paths))
(p/'wlan-download-sources.json').write_text(json.dumps(rows,indent=2)+'\n')
print('Saved',len(rows),'pinned WLAN download/PDMA references.')
