"""Prepared bounded storage installer. Default is host verification only.

Applying or rolling back requires an explicitly supplied reviewed plan hash.
The agent must obtain approval to expand earlier boot_a-only scope before apply.
Never writes a boot image, GPT, an existing Android data extent, or userdata
except its own named staging files. Does not boot XNU or select an active slot.
"""
import argparse,hashlib,json,os,subprocess,time
from pathlib import Path
from prepare_storage_install import prepare
from prepare_system_bundle import verify,digest_file
from storage_metadata_transaction import publish,compatible

P=Path(__file__).resolve().parent;ROOT=P.parent
ADB=ROOT/'.tools/platform-tools/adb.exe';SERIAL='DEVICE_PRIVATE_VALUE'
KNOWN_A='457d49733df628a5282e2b5c33d67f229972469fb2eb8c7b50b56f0dac6dea6d'
KNOWN_B='a0ec206b071258e35348ccd044de4a45dedb1c596aaf5807b5adfb2243ee2e2f'
OUT=P/'storage-loader/install-plan';JOURNAL=OUT/'device-journal.json'

def adb(*args,timeout=120):
    p=subprocess.run([str(ADB),'-s',SERIAL,*args],capture_output=True,timeout=timeout)
    assert p.returncode==0,(args,p.stderr.decode(errors='replace'))
    return p.stdout

def root(command,timeout=120):return adb('exec-out','su','-c',command,timeout=timeout)
def sha(data):return hashlib.sha256(data).hexdigest()
def prefix():return root('dd if=/dev/block/by-name/super bs=4096 count=256 status=none')

def health(plan,old,new,require_old=True,pending=None):
    assert root('id -u').strip()==b'0'
    assert root('getprop ro.product.model').strip()==b'KINGKONG 9'
    assert root('getprop ro.boot.slot_suffix; getprop sys.boot_completed').split()==[b'_a',b'1']
    hashes=root('sha256sum /dev/block/by-name/boot_a /dev/block/by-name/boot_b').decode().splitlines()
    assert [line.split()[0] for line in hashes]==[KNOWN_A,KNOWN_B]
    snapshot=root('snapshotctl dump');assert b'Update state: none' in snapshot and b'Using snapuserd: 0' in snapshot
    assert int(root('blockdev --getsize64 /dev/block/by-name/super'))==plan['super_bytes']
    assert root('dd if=/dev/block/sdc bs=4096 count=8 status=none')==(P/'storage-loader/android-sdc-gpt-prefix.bin').read_bytes()
    current=prefix()
    if require_old:assert current==old,'Live metadata changed; regenerate and review the plan'
    else:compatible(current,old,new,plan['copies'],pending)
    battery=root('dumpsys battery').decode().splitlines()
    values={line.strip().split(':',1)[0]:line.split(':',1)[1].strip() for line in battery if ':' in line}
    assert int(values['level'])>=50 and (values.get('USB powered')=='true' or values.get('AC powered')=='true')
    # Check pipeline error propagation before trusting any range checksum.
    assert root('set -o pipefail; false | true; echo $?').strip()==b'1'
    return current

def stage(local,remote):
    adb('push',str(local),remote,timeout=900)
    assert root('sha256sum '+remote,timeout=600).decode().split()[0]==digest_file(local)

def main():
    ap=argparse.ArgumentParser();g=ap.add_mutually_exclusive_group()
    g.add_argument('--apply',metavar='REVIEWED_PLAN_SHA256');g.add_argument('--rollback',metavar='REVIEWED_PLAN_SHA256')
    g.add_argument('--verify-only',action='store_true');args=ap.parse_args()
    raw=(OUT/'plan.json').read_bytes();plan=json.loads(raw);token=sha(raw)
    old=(P/'dual-slot/super-prefix-proposed.bin').read_bytes()
    new=(P/'storage-loader/metadata-proposal/super-prefix-proposed.bin').read_bytes()
    bundle_info=json.loads((P/'storage-loader/system-bundle/verification.json').read_text())
    allocation=json.loads((P/'storage-loader/system-storage-plan.json').read_text())
    assert prepare(old,new,allocation,bundle_info)==plan
    tests=json.loads((OUT/'verification.json').read_text());assert tests['plan_sha256']==token
    transactions=json.loads((OUT/'transaction-tests.json').read_text())
    assert transactions['plan_sha256']==token and len(transactions['tests'])==8 and all(t['passed'] for t in transactions['tests'])
    for name,digest in transactions['source_sha256'].items():assert digest_file(P/name)==digest
    if args.apply or args.rollback:assert (args.apply or args.rollback)==token,'Review token does not match exact plan'
    bundle=P/'storage-loader/system-bundle/darwin-system.bundle'
    if not args.rollback:
        verify(bundle,bundle_info['manifest']);assert digest_file(bundle)==plan['bundle_sha256']
    if not (args.apply or args.rollback or args.verify_only):
        print(json.dumps({'host_verified':True,'device_writes':False,'plan_sha256':token}));return
    journal=json.loads(JOURNAL.read_text()) if JOURNAL.exists() else {}
    if journal:assert journal['plan_sha256']==token
    if args.rollback:
        assert journal and journal.get('started_from_known_prefix') is True
        health(plan,old,new,False,journal.get('pending_copy'))
    else:
        health(plan,old,new)
    if args.verify_only:
        print('Read-only preflight passed: normal A, stock B, unchanged GPT/super, no OTA, sufficient battery.');return
    if args.apply:assert not journal or journal['phase']=='rolled-back','Unfinished or installed transaction; inspect journal'
    def save(change):
        journal.update(change,plan_sha256=token,updated_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()))
        temp=JOURNAL.with_suffix('.tmp')
        with temp.open('w') as f:
            f.write(json.dumps(journal,indent=2)+'\n');f.flush();os.fsync(f.fileno())
        os.replace(temp,JOURNAL)
    if args.apply:
        (OUT/'device-prefix-before.bin').write_bytes(old)
        save({'phase':'preflight','pending_copy':None,'started_from_known_prefix':True,'bundle_verified_on_device':False})
    remote='/data/local/tmp/hakios-'+token[:16]
    source=P/'dual-slot/super-prefix-proposed.bin' if args.rollback else P/'storage-loader/metadata-proposal/super-prefix-proposed.bin'
    stage(source,remote+'-metadata.bin')
    if args.apply:
        free=int(root('df -k /data/local/tmp').decode().splitlines()[-1].split()[-3])*1024
        assert free>plan['bundle_bytes']+(256<<20)
        stage(bundle,remote+'-system.bundle')
        # Recheck immediately before the first persistent storage write.
        health(plan,old,new)
        save({'phase':'bundle-write'})
        offset=plan['bundle_offset']//4096;blocks=plan['bundle_bytes']//4096
        root(f'dd if={remote}-system.bundle of=/dev/block/by-name/super bs=4096 seek={offset} count={blocks} conv=notrunc,fsync status=none',timeout=900)
        value=root(f'set -o pipefail; dd if=/dev/block/by-name/super bs=4096 skip={offset} count={blocks} status=none | sha256sum',timeout=900).decode().split()[0]
        assert value==plan['bundle_sha256'],'Written bundle checksum mismatch; no metadata published'
        assert prefix()==old
        save({'phase':'bundle-verified','bundle_verified_on_device':True})
    def write_copy(i,data):
        c=plan['copies'][i];target=old if args.rollback else new
        assert data==target[c['offset']:c['offset']+c['bytes']]
        off=c['offset']//4096;count=c['bytes']//4096
        root(f'dd if={remote}-metadata.bin of=/dev/block/by-name/super bs=4096 skip={off} seek={off} count={count} conv=notrunc,fsync status=none')
    publish(prefix,write_copy,save,old,new,plan,rollback=bool(args.rollback),pending=journal.get('pending_copy'))
    health(plan,old,new,require_old=bool(args.rollback))
    assert prefix()==(old if args.rollback else new)
    save({'phase':'rolled-back' if args.rollback else 'installed-awaiting-android-boot-tests','pending_copy':None})
    print(json.dumps(journal,indent=2))

if __name__=='__main__':main()
