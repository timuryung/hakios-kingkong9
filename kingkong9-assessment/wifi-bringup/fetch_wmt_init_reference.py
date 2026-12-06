from pathlib import Path
import hashlib,json,urllib.request
p=Path(__file__).resolve().parent/'reference-mt6789'
base=json.loads((p/'stp-sources.json').read_text())[0]['url'].rsplit('common_main/',1)[0]+'common_main/'
records=[]
for remote,local,marker in (
    ('core/wmt_conf.c','wmt_conf.c',b'coex_config_bt_ctrl'),
    ('core/wmt_func.c','wmt_func.c',b'wmt_func_wifi_on'),
):
    url=base+remote;data=urllib.request.urlopen(url,timeout=30).read()
    assert marker in data,remote
    (p/local).write_bytes(data)
    records.append(dict(url=url,file=local,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data)))
    print(local,len(data))
(p/'wmt-init-sources.json').write_text(json.dumps(records,indent=2)+'\n')
