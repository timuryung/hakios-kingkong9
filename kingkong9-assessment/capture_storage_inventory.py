"""Read storage identity, DT resources and GPT metadata; no device writes."""
import hashlib,json,struct,subprocess,sys,zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'xnu-kernel-mtk-helio/tools'))
from devicetree import parse,regs,strings
OUT=ROOT/'kingkong9-assessment/storage-loader';OUT.mkdir(exist_ok=True)
ADB=ROOT/'.tools/platform-tools/adb.exe'
def root(command):
    p=subprocess.run([str(ADB),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',command],capture_output=True,timeout=90)
    assert p.returncode==0,p.stderr
    return p.stdout
assert b'uid=0(root)' in root('id')
dt=root('cat /sys/firmware/fdt');nodes=dict(parse(dt))
resources=[]
for path in ('/soc/ufshci@11270000','/soc/usb0@11200000','/soc/mmc@11240000'):
    props=nodes[path]
    resources.append({'path':path,'compatible':strings(props['compatible']),
                      'reg':regs(props['reg']),'status':strings(props.get('status',b'okay\0'))})
(OUT/'hardware-resources.json').write_text(json.dumps(resources,indent=2)+'\n')
facts=root('for d in sda sdb sdc mmcblk0; do echo DEVICE=$d; readlink -f /sys/class/block/$d/device; cat /sys/class/block/$d/size /sys/class/block/$d/queue/logical_block_size; done; cat /sys/class/block/mmcblk0/device/type; cat /proc/mounts')
(OUT/'android-storage-inventory.txt').write_bytes(facts)
# Main Android disk only: GPT header and entry array. No userdata contents.
data=root('dd if=/dev/block/sdc bs=4096 count=8 2>/dev/null')
assert len(data)==32768 and data[4096:4104]==b'EFI PART'
h=data[4096:8192];hs,crc=struct.unpack_from('<II',h,12)
assert 92<=hs<=4096
zeroed=bytearray(h[:hs]);zeroed[16:20]=bytes(4)
assert zlib.crc32(zeroed)==crc
entries_lba,count,size,entries_crc=struct.unpack_from('<QIII',h,72)
start=entries_lba*4096;length=count*size
assert size>=128 and start+length<=len(data)
entries=data[start:start+length];assert zlib.crc32(entries)==entries_crc
parts=[]
for off in range(0,length,size):
    e=entries[off:off+size]
    if e[:16]==bytes(16):continue
    first,last=struct.unpack_from('<QQ',e,32)
    parts.append({'name':e[56:128].decode('utf-16-le').rstrip('\0'),'first_lba':first,'last_lba':last})
(OUT/'android-sdc-gpt-prefix.bin').write_bytes(data)
(OUT/'gpt-reference.json').write_text(json.dumps({'block_size':4096,'prefix_bytes':len(data),
    'prefix_sha256':hashlib.sha256(data).hexdigest(),'header_crc_valid':True,'entries_crc_valid':True,
    'partitions':parts,'device_writes':False},indent=2)+'\n')
print(json.dumps({'resources':resources,'gpt_partitions':len(parts),'device_writes':False},indent=2))
