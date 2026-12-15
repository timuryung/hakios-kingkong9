"""Only aggregate receive counters leave the passive driver test."""
import re

def parse(log):
    keys='stage error sent events frames beacons channels reported done'.split()
    rows=re.findall(b'WiFi WLAN receive: '+b' '.join(k.encode()+rb'=(0x[0-9a-f]+)' for k in keys)+rb'\r?\n',log)
    f=dict(zip(keys,(int(v,16) for v in rows[0]))) if len(rows)==1 else {}
    done=bool(f and (f['stage'],f['error'],f['sent'],f['done'])==(5,0,4,1)
              and 1<=f['channels']<=64 and 1<=f['events']<=8192
              and f['frames']+f['events']<=8193 and f['beacons']<=f['frames'])
    labels='glo tx3_count rx0_base rx0_count rx0_cpu rx0_dma rx0_ext tx0_count rx1_cpu irq_mask'.split()
    guard=re.findall(rb'WiFi WLAN guard: bad=(0x[0-9a-f]+)\r?\n',log)
    words=re.findall(rb'WiFi WLAN guard word: (0x[0-9a-f]+) (0x[0-9a-f]+) (0x[0-9a-f]+)\r?\n',log)
    snapshot={}
    if guard or words:
        valid=len(guard)==1 and [int(k,16) for k,_,_ in words]==list(range(10))
        if valid:
            snapshot={labels[int(k,16)]:[int(v,16),int(w,16)] for k,v,w in words}
            snapshot['rejected_mask']=int(guard[0],16)
        done=done and valid and snapshot['rejected_mask']==0
    return dict(fields=f,guard=snapshot,scan_complete=done,beacon_rx_verified=done and f['beacons']>0,
                wifi_functional=False,network_connection_verified=False)
