from pathlib import Path
import hashlib, json, urllib.request
p=Path(__file__).resolve().parent/'reference-mt6789'
base='https://raw.githubusercontent.com/xiaomi-mt6789-devs/kernel_mediatek-modules_connectivity_wlan_core_gen4m/d9ebd8015bffce87b345dc1c4858ab25c79178c0/'
rows=[]
for source in ['include/chips/dma_sch.h','include/nic/connac_dmashdl.h']:
    url=base+source
    with urllib.request.urlopen(url,timeout=30) as r: data=r.read()
    assert data and len(data)<300000
    name='wlan-'+Path(source).name
    target=p/name
    if target.exists(): assert target.read_bytes()==data
    else: target.write_bytes(data)
    rows.append(dict(url=url,file=name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
(p/'wlan-scheduler-sources.json').write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps(rows,indent=2))
