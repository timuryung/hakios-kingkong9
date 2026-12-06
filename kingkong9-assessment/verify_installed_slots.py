"""Boot-test unchanged Android A/B after installing the approved LP mapping."""
import json,subprocess,time
from install_system_bundle import P,ROOT,SERIAL,adb,root,health
OUT=P/'storage-loader/install-plan';journal=json.loads((OUT/'device-journal.json').read_text())
assert journal['phase']=='installed-awaiting-android-boot-tests' and journal['bundle_verified_on_device']
plan=json.loads((OUT/'plan.json').read_text());old=(P/'dual-slot/super-prefix-proposed.bin').read_bytes()
new=(P/'storage-loader/metadata-proposal/super-prefix-proposed.bin').read_bytes()
state={'boot_images_written':False,'plan_sha256':journal['plan_sha256']}
def save(): (OUT/'android-boot-tests.json').write_text(json.dumps(state,indent=2)+'\n')
def wait(slot):
    deadline=time.monotonic()+180
    while time.monotonic()<deadline:
        p=subprocess.run([str(ROOT/'.tools/platform-tools/adb.exe'),'-s',SERIAL,'shell',
            'getprop ro.boot.slot_suffix; getprop sys.boot_completed; getprop ro.build.display.id; getprop ro.boot.veritymode'],capture_output=True,timeout=15)
        values=p.stdout.decode().splitlines()
        if len(values)>=4 and values[0]=='_'+slot and values[1]=='1' and values[3]=='enforcing':return values
        time.sleep(5)
    raise RuntimeError('Android '+slot+' did not return; restore active A through physical Fastboot')
def select(slot):
    adb('reboot','bootloader')
    for args in [('getvar','product'),('set_active',slot),('reboot',)]:
        p=subprocess.run([str(ROOT/'.tools/platform-tools/fastboot.exe'),'-s',SERIAL,*args],capture_output=True,timeout=90)
        with (OUT/'slot-boot-transcript.txt').open('ab') as f:f.write(('fastboot '+' '.join(args)+'\n').encode()+p.stdout+p.stderr)
        assert p.returncode==0,p.stderr
        if args[0]=='getvar':assert b'k6789v1_64' in p.stderr+p.stdout
health(plan,old,new,False);assert root('dd if=/dev/block/by-name/super bs=4096 count=256 status=none')==new
state['phase']='rebooting-a';save();adb('reboot');state['android_a_boot']=wait('a');save()
state['phase']='booting-b';save();select('b');state['android_b_boot']=wait('b');save()
state['phase']='returning-a';save();select('a');state['android_a_return']=wait('a')
health(plan,old,new,False);assert root('dd if=/dev/block/by-name/super bs=4096 count=256 status=none')==new
state.update(phase='verified',normal_rooted_a=True,boot_b_verified=True,approved_metadata_verified=True);save()
journal['phase']='installed-android-verified';(OUT/'device-journal.json').write_text(json.dumps(journal,indent=2)+'\n')
print(json.dumps(state,indent=2))
