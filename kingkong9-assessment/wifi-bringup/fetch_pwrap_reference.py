"""Pinned upstream SWINF2 transaction reference; no phone interaction."""
from pathlib import Path
import base64,hashlib,json,urllib.request
p=Path(__file__).resolve().parent/'reference-mt6789'
url='https://android.googlesource.com/kernel/common/+/6b0139b372d40bd5dafc140b6618b57d13211168/drivers/soc/mediatek/mtk-pmic-wrap.c?format=TEXT'
data=base64.b64decode(urllib.request.urlopen(url,timeout=30).read(),validate=True)
assert b'pwrap_writel(wrp, BIT(29) | adr, PWRAP_WACS2_CMD)' in data
(p/'mtk-pmic-wrap.c').write_bytes(data)
(p/'pwrap-source.json').write_text(json.dumps({'url':url,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)},indent=2)+'\n')
print('Saved pinned PWRAP_CAP_ARB / SWINF2 reference.')
