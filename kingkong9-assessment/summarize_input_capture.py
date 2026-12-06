"""Compare captured cached FT frames with Linux input streams; no device I/O."""
import argparse,collections,json,re
from pathlib import Path
ap=argparse.ArgumentParser();ap.add_argument('directory',type=Path);args=ap.parse_args();p=args.directory
summary={'buttons':{},'touch_events':{},'packets':{}}
for event in ('event0','event1','event2'):
    text=(p/(event+'.txt')).read_text()
    counts=collections.Counter(re.findall(r'EV_KEY\s+(KEY_(?:POWER|VOLUMEUP|VOLUMEDOWN))\s+(DOWN|UP)',text))
    summary['buttons'][event]={f'{key} {state}':count for (key,state),count in counts.items()}
    if event=='event2':
        for axis in ('X','Y'):
            values=[int(x,16) for x in re.findall(r'ABS_MT_POSITION_'+axis+r'\s+([0-9a-f]+)',text)]
            summary['touch_events'][axis]={'samples':len(values),'min':min(values) if values else None,'max':max(values) if values else None}
        summary['touch_events']['contact_edges']=dict(collections.Counter(re.findall(r'BTN_TOUCH\s+(DOWN|UP)',text)))
packets=[];kinds=collections.Counter();bad=[];seen=set()
for line in (p/'cached-packets.txt').read_text().splitlines():
    if not re.fullmatch(r'(?:[0-9a-f]{2} ){61}[0-9a-f]{2}\s*',line):continue
    b=bytes.fromhex(line)
    if b==b'\xff'*62:kinds['all_ff_unavailable']+=1;continue
    if b[1]>>4:kinds['other_format']+=1;continue
    active=0;contacts=[]
    for i in range(10):
        r=b[2+6*i:8+6*i];ident=r[2]>>4
        if ident>=10:break
        event=r[0]>>6;x=((r[0]&15)<<8)|r[1];y=((r[2]&15)<<8)|r[3]
        active+=event in (0,2);contacts.append({'id':ident,'event':event,'x':x,'y':y})
    count=b[1]&15
    if active!=count or any(c['event']==3 or c['x']>1080 or c['y']>2408 for c in contacts):bad.append(b.hex())
    kinds[f'standard_active_{count}']+=1
    if b not in seen:
        packets.append({'hex':b.hex(),'active_count':count,'contacts':contacts});seen.add(b)
summary['packets']={'counts':dict(kinds),'unique_standard_frames':len(packets),'invalid_standard_frames':len(bad)}
(p/'decoded-packets.json').write_text(json.dumps(packets,indent=2)+'\n')
(p/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
