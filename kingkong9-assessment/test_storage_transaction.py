"""Inject partial writes at each metadata copy, then execute the real rollback."""
import hashlib,json
from pathlib import Path
from storage_metadata_transaction import publish
P=Path(__file__).resolve().parent;OUT=P/'storage-loader/install-plan'
plan=json.loads((OUT/'plan.json').read_text())
old=(P/'dual-slot/super-prefix-proposed.bin').read_bytes();new=(P/'storage-loader/metadata-proposal/super-prefix-proposed.bin').read_bytes()
results=[]
for failure in [None,*plan['metadata_write_order']]:
    memory=bytearray(old);journal={};writes=[]
    def read():return bytes(memory)
    def save(change):journal.update(change)
    def write(i,data):
        c=plan['copies'][i];at=c['offset'];assert len(data)==c['bytes']
        assert data in (old[at:at+c['bytes']],new[at:at+c['bytes']])
        writes.append(i)
        if i==failure:
            # An arbitrary torn prefix must be repairable from the bound journal.
            memory[at:at+173]=data[:173]
            raise OSError('Injected interrupted write')
        memory[at:at+c['bytes']]=data
    try:publish(read,write,save,old,new,plan)
    except OSError:assert failure is not None
    else:assert failure is None and memory==new
    label=f'torn-copy-{failure}' if failure is not None else 'complete-install'
    failure=None
    publish(read,write,save,old,new,plan,rollback=True,pending=journal.get('pending_copy'))
    assert memory==old and journal['phase']=='rolled-back'
    results.append({'case':label,'passed':True,'exact_rollback':True})
memory=bytearray(old);memory[4096]^=1
try:publish(lambda:bytes(memory),lambda *a:(_ for _ in ()).throw(AssertionError('Unexpected write')),lambda _:None,old,new,plan)
except AssertionError:results.append({'case':'unexpected-geometry-change','passed':True})
else:raise AssertionError('Accepted unrelated change')
(OUT/'transaction-tests.json').write_text(json.dumps({'device_writes':False,'tests':results,
    'plan_sha256':hashlib.sha256((OUT/'plan.json').read_bytes()).hexdigest(),
    'source_sha256':{name:hashlib.sha256((P/name).read_bytes()).hexdigest() for name in
        ('storage_metadata_transaction.py','install_system_bundle.py','prepare_storage_install.py')}},indent=2)+'\n')
print(json.dumps(results,indent=2))
