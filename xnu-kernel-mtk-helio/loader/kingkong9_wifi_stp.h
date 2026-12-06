/* Bounded STP full-mode codec for WMT diagnostics. No hardware access.
 * Vendor stp_core.c/stp-osal.c provenance: wifi-bringup/reference-mt6789.
 * Caller owns deadlines, TX retries, and transition out of mandatory mode.
 */
#ifndef KINGKONG9_WIFI_STP_H
#define KINGKONG9_WIFI_STP_H
#include <stdint.h>
#include <stdbool.h>
#ifndef KWS_STP_ROOM
#define KWS_STP_ROOM 64u
#endif
enum kwst_event { KWST_MORE, KWST_ACK, KWST_DATA, KWST_DUPLICATE, KWST_ERROR };
struct kwst_parser {
    uint8_t header[4],body[KWS_STP_ROOM],expected,ack,peer_ack,task;
    unsigned state,length,at;
    uint16_t crc;
};
static inline uint16_t kwst_crc(const uint8_t *data,unsigned length)
{
    uint16_t crc=0;
    for(unsigned n=0;n<length;n++) {
        crc^=data[n];
        for(unsigned bit=0;bit<8;bit++) crc=(crc&1)?(uint16_t)((crc>>1)^0xa001):(uint16_t)(crc>>1);
    }
    return crc;
}
static inline void kwst_init(struct kwst_parser *p)
{ volatile uint8_t *z=(volatile uint8_t *)p;for(unsigned n=0;n<sizeof(*p);n++) z[n]=0;p->ack=7;p->peer_ack=7; }
/* Header-only ACKs have no trailing CRC. TX sequence belongs to caller. */
static inline unsigned kwst_encode(uint8_t *out,unsigned room,unsigned seq,unsigned ack,
                                  unsigned task,const uint8_t *data,unsigned length)
{
    unsigned total=length?length+6:4;
    if(length>KWS_STP_ROOM || room<total || seq>7 || ack>7 || task>7 || (length && !data)) return 0;
    out[0]=(uint8_t)(0x80|(seq<<3)|ack);out[1]=(uint8_t)((task<<4)|(length>>8));out[2]=(uint8_t)length;
    out[3]=(uint8_t)(out[0]+out[1]+out[2]);
    if(length) {
        for(unsigned n=0;n<length;n++) out[4+n]=data[n];
        uint16_t crc=kwst_crc(data,length);out[4+length]=(uint8_t)crc;out[5+length]=(uint8_t)(crc>>8);
    }
    return total;
}
static inline enum kwst_event kwst_feed(struct kwst_parser *p,uint8_t b)
{
    if(p->state==0) {
        if((b&0xc0)!=0x80) return KWST_MORE;
        p->header[0]=b;p->state=1;return KWST_MORE;
    }
    if(p->state<4) {
        p->header[p->state++]=b;
        if(p->state<4) return KWST_MORE;
        p->length=((unsigned)(p->header[1]&15)<<8)|p->header[2];p->at=0;
        p->task=(p->header[1]>>4)&7;
        if(b!=(uint8_t)(p->header[0]+p->header[1]+p->header[2]) || p->length>KWS_STP_ROOM ||
           (p->length>64 && p->task!=4) || (p->header[1]&0x80)) {
            p->state=0;return KWST_ERROR;
        }
        if(!p->length) {p->peer_ack=p->header[0]&7;p->state=0;return KWST_ACK;}
        return KWST_MORE;
    }
    if(p->at<p->length) {p->body[p->at++]=b;return KWST_MORE;}
    if(p->at++==p->length) {p->crc=b;return KWST_MORE;}
    p->crc|=(uint16_t)b<<8;p->state=0;
    if(p->crc!=kwst_crc(p->body,p->length)) return KWST_ERROR;
    uint8_t seq=(p->header[0]>>3)&7;
    p->peer_ack=p->header[0]&7;
    if(seq!=p->expected) return seq==p->ack?KWST_DUPLICATE:KWST_ERROR;
    p->ack=seq;p->expected=(seq+1)&7;
    return KWST_DATA;
}
#endif
