/* MT6789 BTIF PIO diagnostic: one read-only WMT STP-mode query.
 * Run only after the MCU reports ready, then reset MCU and restore its EMI.
 * No AP DMA, Wi-Fi function enable, association or RF command.
 * Vendor btif_plat.c/btif_priv.h and wmt_ic_soc.c are captured with hashes.
 */
#ifndef KINGKONG9_WIFI_BTIF_H
#define KINGKONG9_WIFI_BTIF_H
#include "kingkong9_wifi_power.h"
#define KWB_BASE 0x1100c000ULL
struct kwb_parser {unsigned state,length,at,frames,skipped;uint8_t task,body[64];bool matched,invalid;};
static const uint8_t kwb_expected[]={2,4,6,0,0,4,0x11,0,0,0};
static inline void kwb_feed(struct kwb_parser *p,uint8_t b)
{
    if(p->matched || p->invalid) return;
    switch(p->state) {
    case 0: if((b&0xc0)==0x80) p->state=1;else p->skipped++;break;
    case 1: p->task=(b>>4)&7;p->length=(b&15)<<8;p->state=2;break;
    case 2: p->length|=b;p->state=3;break;
    case 3:
        if(!p->length) {p->state=0;p->frames++;break;}
        if(p->length>sizeof(p->body)) {p->invalid=true;break;}
        p->at=0;p->state=4;break;
    case 4:
        if(p->at<p->length) p->body[p->at]=b;
        if(++p->at==p->length+2) {
            /* Mandatory-mode STP has no negotiated CRC/sequence checking. */
            p->frames++;
            bool match=p->task==4 && p->length==sizeof(kwb_expected);
            for(unsigned n=0;match && n<sizeof(kwb_expected);n++) if(p->body[n]!=kwb_expected[n]) match=false;
            p->matched=match;p->state=0;
        }
        break;
    }
    if(p->frames>16 || p->skipped>128) p->invalid=true;
}
struct kwb_result {
    bool prepared,sent,reply,restored;unsigned stage,rx_count;
    uint32_t clock_before,clock_after,before[6],after[6],lsr;
    uint8_t rx[128];struct kwb_parser parser;
};
static const uint32_t kwb_offsets[]={0x0c,0x04,0x48,0x4c,0x60,0x6c};
static const uint32_t kwb_masks[]={0xffffffff,3,1,7,0xff,1};
static const uint32_t kwb_values[]={0,0,0,4,0x18,1};
static inline void kwb_fifos(struct kws_io *io)
{io->write(KWB_BASE+8,2);io->write(KWB_BASE+8,0);io->write(KWB_BASE+8,4);io->write(KWB_BASE+8,0);}
static inline void kwb_cycle_with_probe(struct kws_io *io,struct kwb_result *r,void (*write8)(uint64_t,uint8_t),void (*probe)(struct kws_io *))
{
    volatile uint8_t *zero=(volatile uint8_t *)r;
    for(unsigned n=0;n<sizeof(*r);n++) zero[n]=0;
    r->stage=1;r->restored=true;r->clock_before=io->read(0x10001090);
    /* LK can leave AP clocks on. Ownership is checked at the peripheral,
     * and we change the gate only when it was originally disabled. */
    if(io->read(0x18002600)!=0x1d1e) return;
    if(r->clock_before&(1u<<31)) io->write(0x10001084,1u<<31);
    r->restored=false;
    if(!kwp_wait(io,0x10001090,1u<<31,0)) goto clock_restore;
    r->stage=2;
    for(unsigned n=0;n<6;n++) {
        r->before[n]=io->read(KWB_BASE+kwb_offsets[n]);
        if(r->before[n]==0xffffffff) goto clock_restore;
    }
    r->lsr=io->read(KWB_BASE+0x14);
    /* Never consume or clear an existing transaction, IRQ-owned or DMA FIFO. */
    if((r->before[3]&3) || (r->before[1]&3) || (r->lsr&1) || !(r->lsr&0x40)) goto clock_restore;
    r->prepared=true;r->stage=3;
    for(unsigned n=0;n<6;n++) {
        kwp_bits(io,KWB_BASE+kwb_offsets[n],kwb_masks[n],kwb_values[n]);
        if((io->read(KWB_BASE+kwb_offsets[n])&kwb_masks[n])!=kwb_values[n]) goto register_restore;
    }
    kwb_fifos(io);
    io->write(KWB_BASE+0x64,0);kws_delay(io,150);io->write(KWB_BASE+0x64,1);
    r->stage=4;
    {
        static const uint8_t query[]={0x80,0x40,5,0,1,4,1,0,4,0,0};
        uint64_t start=io->ticks();
        for(unsigned tries=0;tries<100000;tries++) {
            uint64_t elapsed=io->ticks()-start;
            if(elapsed>=io->ticks_per_ms*250) break;
            r->lsr=io->read(KWB_BASE+0x14);
            if(r->lsr&1) {
                uint8_t b=(uint8_t)io->read(KWB_BASE);
                if(r->rx_count<sizeof(r->rx)) r->rx[r->rx_count]=b;
                if(++r->rx_count>512) break;
                /* Keep wake bytes in evidence; only accept a reply after TX. */
                if(r->sent) kwb_feed(&r->parser,b);
                if(r->parser.matched) {r->reply=true;if(probe) probe(io);break;}
                if(r->parser.invalid) break;
            } else if(!r->sent && elapsed>=io->ticks_per_ms*20 && (r->lsr&0x40)) {
                for(unsigned n=0;n<sizeof(query);n++) write8(KWB_BASE,query[n]);
                r->sent=true;r->stage=5;
            } else kws_delay(io,10);
        }
    }
register_restore:
    io->write(KWB_BASE+4,r->before[1]&~3u);
    kwb_fifos(io);io->write(KWB_BASE+0x64,0); /* WAK is write-only. Leave deasserted. */
    r->restored=true;
    for(unsigned n=6;n>0;n--) kwp_bits(io,KWB_BASE+kwb_offsets[n-1],kwb_masks[n-1],r->before[n-1]);
    for(unsigned n=0;n<6;n++) {
        r->after[n]=io->read(KWB_BASE+kwb_offsets[n]);
        if((r->after[n]&kwb_masks[n])!=(r->before[n]&kwb_masks[n])) r->restored=false;
    }
clock_restore:
    if(r->clock_before&(1u<<31)) io->write(0x10001080,1u<<31);
    r->clock_after=io->read(0x10001090);
    if(!r->prepared) r->restored=true;
    if((r->clock_after&(1u<<31))!=(r->clock_before&(1u<<31))) r->restored=false;
}
static inline void kwb_cycle(struct kws_io *io,struct kwb_result *r,void (*write8)(uint64_t,uint8_t))
{kwb_cycle_with_probe(io,r,write8,0);}
#endif
