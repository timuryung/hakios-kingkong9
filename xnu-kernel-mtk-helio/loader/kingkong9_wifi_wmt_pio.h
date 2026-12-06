/* BTIF PIO binding for bounded WMT mode negotiation. No DMA or IRQ enable. */
#ifndef KINGKONG9_WIFI_WMT_PIO_H
#define KINGKONG9_WIFI_WMT_PIO_H
#include "kingkong9_wifi_wmt.h"
static struct kws_io *kwmt_pio_io;
static void (*kwmt_pio_write8)(uint64_t,uint8_t);
static inline bool kwmt_pio_send(const uint8_t *data,unsigned length)
{
    struct kws_io *io=kwmt_pio_io;
    if(!length || length>16) return false;
    uint64_t start=io->ticks();
    for(unsigned tries=0;tries<10000;tries++) {
        if(io->read(KWB_BASE+0x14)&0x40) {
            for(unsigned i=0;i<length;i++) kwmt_pio_write8(KWB_BASE,data[i]);
            return true;
        }
        if(io->ticks()-start>=io->ticks_per_ms*10) break;
        kws_delay(io,1);
    }
    return false;
}
static inline int kwmt_pio_read(unsigned us)
{
    struct kws_io *io=kwmt_pio_io;uint64_t start=io->ticks();
    uint64_t timeout=(io->ticks_per_ms*us+999)/1000;
    for(unsigned tries=0;tries<10000;tries++) {
        if(io->read(KWB_BASE+0x14)&1) return (int)(io->read(KWB_BASE)&255);
        if(io->ticks()-start>=timeout) break;
        kws_delay(io,1);
    }
    return -1;
}
static inline void kwmt_pio_delay(unsigned us) {kws_delay(kwmt_pio_io,us);}
static inline void kwmt_pio_negotiate_with_probe(struct kws_io *io,struct kwmt_result *r,void (*write8)(uint64_t,uint8_t),void (*probe)(struct kwmt_io *,struct kwst_parser *))
{
    kwmt_pio_io=io;kwmt_pio_write8=write8;
    struct kwmt_io transport={kwmt_pio_send,kwmt_pio_read,kwmt_pio_delay};
    kwmt_negotiate_with_probe(&transport,r,probe);
    kwmt_pio_io=0;kwmt_pio_write8=0;
}
static inline void kwmt_pio_negotiate(struct kws_io *io,struct kwmt_result *r,void (*write8)(uint64_t,uint8_t))
{kwmt_pio_negotiate_with_probe(io,r,write8,0);}
#endif
