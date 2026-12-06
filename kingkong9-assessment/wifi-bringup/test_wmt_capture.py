from decode_wmt_capture import decode,crc16
def frame(task,payload):
    h=[0x80,task<<4,len(payload)];crc=crc16(payload)
    return bytes(h+[sum(h)&255])+payload+bytes([crc&255,crc>>8])
wmt=frame(4,b'\x02\x14\x02\x00\x00\x01')
info=frame(6,b'calibration diagnostic text')
crash=frame(5,b'<ASSERT> rf_cal.c #42')
rows=decode(b'\x86\x00\x00\x86'+wmt+info+crash)
assert len(rows)==4 and rows[0]['ack_only'] and rows[1]['crc_ok']
assert rows[2]['firmware_diagnostic'] and not rows[2]['assertion_marker']
assert rows[3]['assertion_marker'] and rows[3]['diagnostic_text']=='<ASSERT> rf_cal.c #42'
assert not decode(crash[:-5])[0]['complete']
bad=bytearray(wmt);bad[3]^=1;assert decode(bad)[0]['error']=='invalid header checksum'
bad=bytearray(wmt);bad[-1]^=1;assert not decode(bad)[0]['crc_ok']
print('PASS capture decoding: ACK, WMT CRC, INFO versus assertion, truncation and corruption')
