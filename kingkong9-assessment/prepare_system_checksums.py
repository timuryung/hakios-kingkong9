import hashlib,json,subprocess
from pathlib import Path
from prepare_system_bundle import digest_file
P=Path(__file__).resolve().parent
linux=lambda p:'/mnt/c/'+str(p.relative_to('C:/')).replace('\\','/')
out=P/'storage-loader/full-image-plan';out.mkdir(exist_ok=True)
subprocess.run(['wsl.exe','-d','Ubuntu','--','clang','-O2','-Wall','-Werror',linux(P/'system_fnv.c'),'-o',linux(out/'system_fnv')],check=True,timeout=120)
manifest=json.loads((P/'components/manifest.json').read_text());report={}
for name in ('root.apfs','system.apfs'):
    path=P/'components'/name;digest=digest_file(path);assert digest==manifest['files'][name]['sha256']
    r=subprocess.run(['wsl.exe','-d','Ubuntu','--',linux(out/'system_fnv'),linux(path)],capture_output=True,check=True,timeout=180)
    size,fnv=r.stdout.decode().split();assert int(size)==path.stat().st_size
    report[name]={'bytes':int(size),'sha256':digest,'fnv1a64':int(fnv,16)}
    print(name,report[name],flush=True)
assert report['root.apfs']['fnv1a64']==0x9a0b8a3b39923d27
(out/'checksums.json').write_text(json.dumps(report,indent=2)+'\n')
