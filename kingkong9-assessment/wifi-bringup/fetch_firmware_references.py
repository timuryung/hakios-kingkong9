"""Vendor ROM/firmware header and flavor-selection reference sources."""
from pathlib import Path
import concurrent.futures,hashlib,json,urllib.request
p=Path(__file__).resolve().parent/'reference-mt6789'
common='https://raw.githubusercontent.com/xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_common/vic/common_main/'
gen='https://raw.githubusercontent.com/xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_wlan_core_gen4m/d9ebd8015bffce87b345dc1c4858ab25c79178c0/'
urls={
 'wmt_ic_soc.c':common+'core/wmt_ic_soc.c',
 'wmt_core.h':common+'core/include/wmt_core.h',
 'wmt_ctrl.c':common+'core/wmt_ctrl.c',
 'mtk_wcn_consys_hw.c':common+'platform/mtk_wcn_consys_hw.c',
 'gen4m-mt6789-plat_priv.c':gen+'os/linux/plat/mt6789/plat_priv.c',
 'gen4m-axi.c':gen+'os/linux/hif/axi/axi.c',
 'gen4m-gl_kal.c':gen+'os/linux/gl_kal.c',
 'gen4m-fw_dl.c':gen+'common/wlan_lib.c',
}
def fetch(item):
    name,url=item;data=urllib.request.urlopen(url,timeout=30).read();(p/name).write_bytes(data)
    return dict(file=name,url=url,bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:result=list(pool.map(fetch,urls.items()))
(p/'firmware-sources.json').write_text(json.dumps(result,indent=2)+'\n')
print('Saved',len(result),'firmware references.')
