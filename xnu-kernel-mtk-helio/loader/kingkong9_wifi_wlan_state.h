/* Bounded driver-ownership handshake and read-only WLAN DMA baseline.
 * Only LPCTL is written (documented ownership command bits). No DMA enable,
 * interrupt enable, ring programming or firmware/network commands.
 * Must be called inside the initialized MCU's reset/EMI-rollback lifetime.
 */
#ifndef KINGKONG9_WIFI_WLAN_STATE_H
#define KINGKONG9_WIFI_WLAN_STATE_H
#include "kingkong9_wifi_supplies.h"
#define KWLS_BASE 0x18000000ULL
#define KWLS_LPCTL (KWLS_BASE+0x7000)
struct kwls_result {
    bool entered,owned,restored,idle,rings_empty;
    unsigned stage;uint32_t before,after,control[10],tx[16][4],rx[4][4];
};
static const uint32_t kwls_offsets[]={0x4208,0x4200,0x4204,0x4154,0x4100,
    0x4160,0x41f4,0x4260,0x4264,0x40a8};
static inline bool kwls_wait(struct kws_io *io,bool firmware)
{
    uint64_t began=io->ticks();
    for(unsigned n=0;n<20000;n++) {
        uint32_t own=io->read(KWLS_LPCTL);
        if(own!=0xffffffff && (own&1)==(unsigned)firmware) return true;
        if(io->ticks()-began>=io->ticks_per_ms*2000) break;
        kws_delay(io,100);
    }
    return false;
}
static inline void kwls_snapshot(struct kws_io *io,struct kwls_result *r)
{
    volatile uint8_t *zero=(volatile uint8_t *)r;
    for(unsigned i=0;i<sizeof(*r);i++) zero[i]=0;
    r->restored=true;r->stage=1;r->before=io->read(KWLS_LPCTL);r->after=r->before;
    if(r->before==0xffffffff) return;
    r->entered=true;r->restored=false;r->stage=2;
    io->write(KWLS_LPCTL,2);
    if(!kwls_wait(io,false)) goto restore;
    r->owned=true;r->stage=3;
    for(unsigned i=0;i<10;i++) r->control[i]=io->read(KWLS_BASE+kwls_offsets[i]);
    r->idle=(r->control[0]&15)==0;
    r->rings_empty=true;
    for(unsigned ring=0;ring<16;ring++) for(unsigned field=0;field<4;field++) {
        uint32_t v=io->read(KWLS_BASE+0x4300+ring*16+field*4);
        r->tx[ring][field]=v;
        if(v==0xffffffff || (field>0 && v)) r->rings_empty=false;
    }
    for(unsigned ring=0;ring<4;ring++) for(unsigned field=0;field<4;field++) {
        uint32_t v=io->read(KWLS_BASE+0x4400+ring*16+field*4);
        r->rx[ring][field]=v;
        if(v==0xffffffff || (field>0 && v)) r->rings_empty=false;
    }
    r->stage=4;
restore:
    io->write(KWLS_LPCTL,r->before&1?1:2);
    r->restored=kwls_wait(io,(r->before&1)!=0);
    r->after=io->read(KWLS_LPCTL);
}
#endif
