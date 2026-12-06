"""Validate proposed metadata with Android's liblp using temporary files only."""
import hashlib,json,subprocess
from pathlib import Path
P=Path(__file__).resolve().parent;ROOT=P.parent;OUT=P/'storage-loader/metadata-proposal'
ADB=ROOT/'.tools/platform-tools/adb.exe';SERIAL='DEVICE_PRIVATE_VALUE'
def adb(*args):return subprocess.run([str(ADB),'-s',SERIAL,*args],capture_output=True,timeout=60)
def root(cmd):
    r=adb('exec-out','su','-c',cmd)
    return r.stdout+r.stderr
assert b'uid=0(root)' in root('id')
assert root('getprop sys.boot_completed').strip()==b'1'
expected=(P/'dual-slot/super-prefix-proposed.bin').read_bytes()
assert root('dd if=/dev/block/by-name/super bs=4096 count=256 2>/dev/null')==expected
report=json.loads((OUT/'verification.json').read_text());tag=report['candidate_prefix_sha256'][:12]
broken=bytearray((OUT/'copy-0-inspect.img').read_bytes());broken[4096+48]^=1
(OUT/'invalid-control.img').write_bytes(broken)
results=[]
for label,name,valid in [('slot-a','copy-0-inspect.img',True),('slot-b','copy-1-inspect.img',True),
                         ('slot-c','copy-2-inspect.img',True),('invalid','invalid-control.img',False)]:
    temp=f'/data/local/tmp/hakios-darwin-{tag}-{label}.img';dest=f'/metadata/hakios-darwin-{tag}-{label}.img'
    assert root(f'if [ -e {temp} ] || [ -e {dest} ]; then echo EXISTS; else echo CLEAR; fi').strip()==b'CLEAR'
    pushed=adb('push',str(OUT/name),temp);assert pushed.returncode==0,pushed.stderr
    try:
        root(f'cp {temp} {dest} && chmod 644 {dest} && chcon u:object_r:system_file:s0 {dest}')
        assert root(f'sha256sum {dest}').decode().split()[0]==hashlib.sha256((OUT/name).read_bytes()).hexdigest()
        output=root(f'lpdump {dest}');(OUT/(label+'-android-lpdump.txt')).write_bytes(output)
        if valid:assert b'Metadata version: 10.2' in output and b'Name: darwin' in output and b'Failed' not in output,output
        else:assert b'Failed to read metadata' in output,output
        results.append({'case':label,'expected_valid':valid,'passed':True})
    finally:
        root(f'rm -f {dest} {temp}')
assert root('dd if=/dev/block/by-name/super bs=4096 count=256 2>/dev/null')==expected
report.update(android_liblp_validation=results,live_metadata_unchanged=True,temporary_files_removed=True)
(OUT/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'checks':results,'live_metadata_unchanged':True,'partition_changes_applied':False},indent=2))
