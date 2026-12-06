"""Read exactly the four-byte FM strap field in the vendor launcher.
Addresses are established by the captured binary's default setup, log call
and HIF ioctl disassembly; this does not read network configuration.
"""
from pathlib import Path
import subprocess,struct,json,hashlib
p=Path(__file__).resolve().parent;adb=p.parents[1]/'.tools/platform-tools/adb.exe'
binary=(p/'wmt_launcher').read_bytes()
assert hashlib.sha256(binary).hexdigest()=='77923ddadcd283cbffa6689f31f55b1fb11aae98df90a3975429dc1170213f35'
# LDR D0,[page1000+4a0]; STR D0,[page8000+870], setting mode and FM.
assert struct.unpack_from('<I',binary,0x46d8)[0]==0xfd425100
assert struct.unpack_from('<I',binary,0x46e4)[0]==0xfd043900
default_mode,default_fm=struct.unpack_from('<II',binary,0x14a0)
assert 0<=default_fm<=15
def root(cmd):
    r=subprocess.run([str(adb),'-s','DEVICE_PRIVATE_VALUE','exec-out','su','-c',cmd],capture_output=True,timeout=20)
    assert r.returncode==0,(cmd,r.stderr.decode(errors='replace'))
    return r.stdout
pids=root('pidof wmt_launcher').split();assert len(pids)==1 and pids[0].isdigit();pid=int(pids[0])
assert root(f'cat /proc/{pid}/cmdline').split(b'\0')[0]==b'/vendor/bin/wmt_launcher'
maps=root(f'cat /proc/{pid}/maps').decode().splitlines()
origins=[int(s.split()[0].split('-')[0],16) for s in maps if s.endswith('/vendor/bin/wmt_launcher') and int(s.split()[2],16)==0]
assert len(origins)==1
address=origins[0]+0x8874
assert any(int(s.split()[0].split('-')[0],16)<=address and address+4<=int(s.split()[0].split('-')[1],16) and s.split()[1].startswith('rw') for s in maps)
data=root(f'dd if=/proc/{pid}/mem bs=4 skip={address//4} count=1 2>/dev/null')
assert len(data)==4
value=struct.unpack('<I',data)[0];assert 0<=value<=15
out=dict(binary_sha256=hashlib.sha256(binary).hexdigest(),field_relative_address='0x8874',
    default_fm=default_fm,observed_fm=value,process_memory_bytes_read=4,source='Vendor wmt_launcher FM strap field',
    device_writes=False,network_configuration_read=False)
(p/'android-fm-strap.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
