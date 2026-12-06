/* FT8725 standard reports captured from this phone. No hardware access. */
#ifndef KINGKONG9_FT_PACKET_H
#define KINGKONG9_FT_PACKET_H
#include <stdint.h>
#include <stdbool.h>
struct kk9_ft_contact { uint16_t x,y; uint8_t id,event; };
struct kk9_ft_frame { unsigned count,active; struct kk9_ft_contact contacts[10]; };
static bool kk9_ft_decode(const uint8_t *bytes,unsigned length,struct kk9_ft_frame *out)
{
    struct kk9_ft_frame frame={0};
    unsigned seen=0;
    if (length!=62 || (bytes[1]>>4)!=0 || (bytes[1]&15)>10) return false;
    for (unsigned i=0;i<10;i++) {
        const uint8_t *r=bytes+2+6*i;
        unsigned id=r[2]>>4,event=r[0]>>6;
        if (id>=10) break;
        unsigned x=((r[0]&15)<<8)|r[1],y=((r[2]&15)<<8)|r[3];
        if (event==3 || x>1080 || y>2408 || (seen&(1u<<id))) return false;
        seen|=1u<<id;
        frame.contacts[frame.count++]=(struct kk9_ft_contact){x,y,id,event};
        frame.active+=(event==0 || event==2);
    }
    if (frame.active!=(bytes[1]&15)) return false;
    *out=frame;
    return true;
}
#endif
