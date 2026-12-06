"""Offline STP capture decoding. Diagnostic packets never count as WMT success.
Task5 (STP) and task6 (INFO) use vendor MTKSTP_FW_MSG handling: their trailer
is discarded and they do not advance the reliable command sequence.
"""
from pathlib import Path
import json,re,sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from parse_wifi_stp import crc16
def decode(raw):
    raw=bytes(raw);rows=[];at=0
    while at<len(raw):
        start=at
        if raw[at]&0xc0!=0x80:
            rows.append(dict(offset=at,error='non-header byte',byte=raw[at]));at+=1;continue
        if len(raw)-at<4:
            rows.append(dict(offset=at,error='truncated header',raw=raw[at:].hex()));break
        h=raw[at:at+4];length=((h[1]&15)<<8)|h[2];task=(h[1]>>4)&7
        row=dict(offset=at,header=h.hex(),header_checksum_ok=h[3]==sum(h[:3])&255,
                 task=task,sequence=(h[0]>>3)&7,ack=h[0]&7,nak=bool(h[1]&0x80),declared_length=length)
        if not row['header_checksum_ok']:
            row['error']='invalid header checksum';rows.append(row);break
        if not length:
            row['ack_only']=True;rows.append(row);at+=4;continue
        payload=raw[at+4:min(at+4+length,len(raw))];end=at+length+6
        row.update(payload_hex=payload.hex(),captured_length=len(payload),complete=end<=len(raw))
        row['firmware_diagnostic']=task in (5,6)
        if task in (5,6):
            row['diagnostic_text']=''.join(chr(b) if b in (9,10,13) or 32<=b<127 else f'\\x{b:02x}' for b in payload)
            row['assertion_marker']=bool(re.search(rb'assert|exception|\{reset\}',payload,re.I))
            row['crc_checked']=False
        elif row['complete']:
            row['crc_checked']=True;row['crc_ok']=crc16(payload)==int.from_bytes(raw[end-2:end],'little')
        rows.append(row)
        if not row['complete']:break
        at=end
        assert at>start
    return rows
if __name__=='__main__':
    revision=sys.argv[1];assert re.fullmatch(r'wifi-init-v[0-9]+',revision)
    root=Path(__file__).resolve().parent.parent/'xnu-bringup'/('checkpoint-20-avb-'+revision)
    result=json.loads((root/'wifi-init-result.json').read_text())
    assert result.get('raw'),'No raw capture in this revision'
    rows=decode(result['raw'])
    out=dict(image_sha256=result['image_sha256'],log_sha256=result['log_sha256'],frames=rows,
             diagnostic_only=True,wifi_functional=False)
    (root/'wifi-init-capture-decoded.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps(out,indent=2))
