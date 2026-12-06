/* Optional WMT RX wrapper for vendor out-of-band diagnostic packets.
 * NOT integrated into a boot image: enable only after native capture identifies
 * INFO task6. stp_core.c MTKSTP_FW_MSG discards its two-byte trailer and does
 * not send a reliable-protocol ACK or advance sequence state. Task5 remains
 * fatal here: firmware assertions must never be mistaken for calibration OK.
 */
#ifndef KINGKONG9_WIFI_STP_DIAGNOSTIC_H
#define KINGKONG9_WIFI_STP_DIAGNOSTIC_H
#include "kingkong9_wifi_stp.h"
#define KWSTD_LOG 5
struct kwstd_state {bool active;unsigned length,at,messages;uint32_t header;uint8_t text[64];};
static inline int kwstd_feed(struct kwst_parser *p,struct kwstd_state *d,uint8_t b)
{
    if(d->active) {
        if(d->at<d->length && d->at<sizeof(d->text)) d->text[d->at]=b;
        d->at++;
        if(d->at==d->length+2) {d->active=false;d->messages++;return KWSTD_LOG;}
        return KWST_MORE;
    }
    if(p->state==3 && ((p->header[1]>>4)&7)>=5 && ((p->header[1]>>4)&7)<=6 &&
       b==(uint8_t)(p->header[0]+p->header[1]+p->header[2])) {
        p->header[3]=b;p->task=(p->header[1]>>4)&7;
        p->length=((unsigned)(p->header[1]&15)<<8)|p->header[2];p->at=0;p->state=0;
        if(p->task==5 || (p->header[1]&0x80) || !p->length || p->length>2048) return KWST_ERROR;
        d->active=true;d->length=p->length;d->at=0;
        d->header=p->header[0]|((uint32_t)p->header[1]<<8)|((uint32_t)p->header[2]<<16)|((uint32_t)b<<24);
        volatile uint8_t *z=d->text;for(unsigned i=0;i<sizeof(d->text);i++) z[i]=0;
        return KWST_MORE;
    }
    return kwst_feed(p,b);
}
#endif
