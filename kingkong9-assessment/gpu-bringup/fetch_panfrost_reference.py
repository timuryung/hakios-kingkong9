"""Pin Linux v6.12 GPU register/reset/MMU references for the G57 diagnostic."""
import hashlib, json, urllib.request
from pathlib import Path
p=Path(__file__).resolve().parent/'reference-panfrost'
p.mkdir(exist_ok=True)
manifest=[]
for name in ('panfrost_regs.h','panfrost_gpu.c','panfrost_mmu.c','panfrost_job.c'):
    url='https://raw.githubusercontent.com/torvalds/linux/v6.12/drivers/gpu/drm/panfrost/'+name
    data=urllib.request.urlopen(url,timeout=30).read()
    (p/name).write_bytes(data)
    manifest.append({'url':url,'file':name,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)})
(p/'sources.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('Saved',len(manifest),'primary reference files')
