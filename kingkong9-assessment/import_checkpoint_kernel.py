import hashlib,json,shutil,struct
from pathlib import Path
p=Path(__file__).resolve().parent
source=Path(r'\\wsl.localhost\Ubuntu\home\port-builder\xnu-8796-kingkong9\BUILD\obj\DEVELOPMENT_ARM64_BCM2837\mach.development.bcm2837')
data=source.read_bytes()
assert struct.unpack_from('<II',data)==(0xfeedfacf,0x100000c)
dest=p/'components/xnu-arm64.experimental.macho'
old=dest.read_bytes(); old_hash=hashlib.sha256(old).hexdigest()
archive=p/'components/kernel-history'; archive.mkdir(exist_ok=True)
(archive/(old_hash+'.macho')).write_bytes(old)
dest.write_bytes(data)
m_path=p/'components/manifest.json'; m=json.loads(m_path.read_text())
m['files'][dest.name].update(bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
if hashlib.sha256(data).hexdigest()!=old_hash:
    m['device_boot_tested']=False
    m['current_kernel_device_boot_tested']=False
m_path.write_text(json.dumps(m,indent=2)+'\n')
print(m['files'][dest.name])
