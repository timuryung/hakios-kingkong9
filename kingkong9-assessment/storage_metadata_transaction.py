"""Bounded six-copy publication and rollback; callbacks own durable I/O."""
import hashlib

def compatible(current,old,new,copies,pending=None):
    assert len(current)==len(old)==len(new)
    allowed=bytearray(old)
    for c in copies:
        at=c['offset'];end=at+c['bytes'];part=current[at:end]
        assert part in (old[at:end],new[at:end]) or c['copy']==pending,'Unexpected metadata writer'
        allowed[at:end]=part
    assert bytes(allowed)==current,'Unexpected changes outside metadata copies'

def publish(read_prefix,write_copy,save,old,new,plan,rollback=False,pending=None):
    target=old if rollback else new
    compatible(read_prefix(),old,new,plan['copies'],pending if rollback else None)
    for i in plan['metadata_write_order']:
        c=plan['copies'][i];at=c['offset'];end=at+c['bytes']
        before=read_prefix()
        compatible(before,old,new,plan['copies'],pending if rollback else None)
        data=target[at:end]
        if before[at:end]==data:continue
        save({'phase':'rollback-copy' if rollback else 'publish-copy','pending_copy':i})
        write_copy(i,data)
        expected=bytearray(before);expected[at:end]=data
        assert read_prefix()==bytes(expected),'Metadata readback mismatch'
        if i==pending:pending=None
        save({'phase':'rollback-copy-verified' if rollback else 'publish-copy-verified','pending_copy':None})
    assert read_prefix()==target,'Final prefix mismatch'
    save({'phase':'rolled-back' if rollback else 'metadata-published','pending_copy':None})
