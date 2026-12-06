/* MT6789 identify-and-restore checkpoint, MCU held in reset throughout.
 * Register definitions: vendor mt6789_pos_gen.{c,h}, scpsys.h,
 * clk-mt6789-bus.c and mtk-clkbuf-dcxo-6366.h under wifi-bringup/reference-mt6789.
 * Never downloads firmware, configures DMA, changes EMI mappings or transmits.
 */
#ifndef KINGKONG9_WIFI_POWER_H
#define KINGKONG9_WIFI_POWER_H
#include "kingkong9_wifi_supplies.h"
struct kwp_result {
    bool prepared, identified, restored, domain_touched, bus_touched;
    unsigned stage;
    uint32_t before[9],after[9],xo_before,xo_after,id,config,hw,fw;
};
static const uint64_t kwp_saved[]={0x10006000,0x10006304,0x10007018,
    0x10005460,0x10005470,0x11ea0010,0x100010c8,0x10001220,0x10001250};
static const uint32_t kwp_masks[]={0xffff,0x1f,0x1000,0x77777770,0x77,0x3ffffff8,1u<<28,0x46000,0x400};
static inline void kwp_bits(struct kws_io *io,uint64_t a,uint32_t mask,uint32_t bits)
{io->write(a,(io->read(a)&~mask)|(bits&mask));}
static inline bool kwp_wait(struct kws_io *io,uint64_t a,uint32_t mask,uint32_t value)
{
    uint64_t start=io->ticks();
    for(unsigned i=0;i<10000;i++) {
        if((io->read(a)&mask)==value) return true;
        if(io->ticks()-start>=io->ticks_per_ms*5) break;
        kws_delay(io,10);
    }
    return false;
}
static inline void kwp_rgu(struct kws_io *io,uint32_t bit)
{io->write(0x10007018,0x88000000|(io->read(0x10007018)&0xffefff)|(bit&0x1000));}
static inline bool kwp_restore(struct kws_io *io,struct kwp_result *r)
{
    if(!r->prepared) return true;
    if(r->bus_touched) {
        const uint32_t bits[]={1u<<13,1u<<18,1u<<14,1u<<10};
        for(unsigned n=0;n<4;n++) {
            uint64_t set=n==3?0x100012a8:0x100012a0,ack=n==3?0x10001258:0x10001228;
            io->write(set,bits[n]);
            if(!kwp_wait(io,ack,bits[n],bits[n])) return false;
        }
    }
    if(r->domain_touched) {
        kwp_bits(io,0x10006304,2,2);kwp_bits(io,0x10006304,1,0);
        kwp_bits(io,0x10006304,16,16);kws_delay(io,1);
        kwp_bits(io,0x10006304,4,0);kwp_bits(io,0x10006304,8,0);
        if(!kwp_wait(io,0x1000616c,2,0)||!kwp_wait(io,0x10006170,2,0)) return false;
        kwp_bits(io,0x10006304,0x1f,r->before[1]);
    }
    /* Restore software protection requests only after the domain is off. */
    for(unsigned n=0;n<2;n++) {
        uint64_t set=n?0x100012a8:0x100012a0,clr=set+4;
        uint32_t mask=n?0x400:0x46000,want=r->before[7+n]&mask;
        io->write(set,want);io->write(clr,mask&~want);
    }
    kwp_rgu(io,r->before[2]);
    for(unsigned n=3;n<6;n++) kwp_bits(io,kwp_saved[n],kwp_masks[n],r->before[n]);
    io->write((r->before[6]&(1u<<28))?0x100010c0:0x100010c4,1u<<28);
    io->write(0x10006000,0x0b160000|(r->before[0]&0xffff));
    struct kws_result counter;counter.writes=0;
    if(!kws_write(io,&counter,0x788,r->xo_before)||!kws_read(io,0x788,&r->xo_after)) return false;
    bool ok=r->xo_after==r->xo_before;
    for(unsigned n=0;n<9;n++) {
        r->after[n]=io->read(kwp_saved[n]);
        if((r->before[n]&kwp_masks[n])!=(r->after[n]&kwp_masks[n])) ok=false;
    }
    return ok;
}
static inline void kwp_cycle_with_probe(struct kws_io *io,struct kwp_result *r,void (*probe)(struct kws_io *))
{
    volatile uint8_t *bytes=(volatile uint8_t *)r;
    for(unsigned i=0;i<sizeof(*r);i++) bytes[i]=0;
    r->stage=1;r->restored=true;
    if((io->read(0x1000616c)&2)||(io->read(0x10006170)&2)||!kws_read(io,0x788,&r->xo_before)) return;
    for(unsigned n=0;n<9;n++) {
        r->before[n]=io->read(kwp_saved[n]);
        if(r->before[n]==0xffffffff) return;
    }
    if((r->before[1]&0x1f)!=0x12) return;
    r->prepared=true;r->restored=false;
    struct kws_result counter;counter.writes=0;
    r->stage=2;
    /* Vendor ON control: mode 0 (software), XO2_EN_M=1; other XOs untouched. */
    if(!kws_write(io,&counter,0x788,(r->xo_before&~0x38u)|0x20)) goto done;
    kws_delay(io,2000);
    kwp_bits(io,0x10005460,0x77777770,0x11111110);
    kwp_bits(io,0x10005470,0x77,0x11);
    kwp_bits(io,0x11ea0010,0x3ffffff8,0x9048);
    if((io->read(0x10005460)&0x77777770)!=0x11111110 ||
       (io->read(0x10005470)&0x77)!=0x11 || (io->read(0x11ea0010)&0x3ffffff8)!=0x9048) goto done;
    kws_delay(io,150);
    r->stage=3;kwp_rgu(io,0x1000);
    if(!(io->read(0x10007018)&0x1000)) goto done;
    io->write(0x10006000,0x0b160001|(r->before[0]&0xffff));
    io->write(0x100010c4,1u<<28);
    r->stage=4;if(!kwp_wait(io,0x100010c8,1u<<28,0)) goto done;
    r->domain_touched=true;r->stage=5;
    /* CCF sequence sets both ON requests before polling their acknowledgements. */
    kwp_bits(io,0x10006304,4,4);kwp_bits(io,0x10006304,8,8);
    if(!kwp_wait(io,0x1000616c,2,2)||!kwp_wait(io,0x10006170,2,2)) goto done;
    kws_delay(io,100);
    kwp_bits(io,0x10006304,16,0);kwp_bits(io,0x10006304,2,0);kwp_bits(io,0x10006304,1,1);
    kws_delay(io,5010);
    r->bus_touched=true;
    {
        const uint32_t bits[]={1u<<10,1u<<14,1u<<18,1u<<13};
        for(unsigned n=0;n<4;n++) {
            uint64_t clr=n==0?0x100012ac:0x100012a4,ack=n==0?0x10001258:0x10001228;
            r->stage=6+n;io->write(clr,bits[n]);
            if(!kwp_wait(io,ack,bits[n],0)) goto done;
        }
    }
    r->stage=10;
    if((io->read(0x10006304)&0x1f)!=0xd || !(io->read(0x10007018)&0x1000)) goto done;
    /* The four documented identity registers only; MCU reset remains asserted. */
    r->id=io->read(0x180b1010);
    r->config=io->read(0x180b101c);
    r->hw=io->read(0x18002000);r->fw=io->read(0x18002004);
    r->identified=r->id==0x100c0000 && (r->config&15)==1 && (r->hw&0xffff)==0x8a00 && (r->fw&0xffff)==0x8a00;
    if(r->identified && probe) probe(io);
done:
    r->restored=kwp_restore(io,r);
}
static inline void kwp_cycle(struct kws_io *io,struct kwp_result *r) {kwp_cycle_with_probe(io,r,0);}
#endif
