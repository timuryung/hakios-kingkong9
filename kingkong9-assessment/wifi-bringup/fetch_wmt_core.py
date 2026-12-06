from pathlib import Path
import urllib.request,hashlib,json
p=Path(__file__).resolve().parent/'reference-mt6789'
url='https://raw.githubusercontent.com/xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_common/vic/common_main/core/wmt_core.c'
data=urllib.request.urlopen(url,timeout=30).read()
assert b'opfunc_pwr_on' in data
(p/'wmt_core.c').write_bytes(data)
(p/'wmt-core-source.json').write_text(json.dumps(dict(url=url,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data)),indent=2)+'\n')
print('Saved WMT power/transport ordering source:',len(data),'bytes')
url='https://raw.githubusercontent.com/xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_common/vic/common_main/platform/include/mtk_wcn_consys_hw.h'
data=urllib.request.urlopen(url,timeout=30).read()
assert b'CONSYS_REG_WRITE_OFFSET_RANGE' in data
(p/'mtk_wcn_consys_hw.h').write_bytes(data)
(p/'consys-macros-source.json').write_text(json.dumps(dict(url=url,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data)),indent=2)+'\n')
print('Saved CONNSYS register macros:',len(data),'bytes')
