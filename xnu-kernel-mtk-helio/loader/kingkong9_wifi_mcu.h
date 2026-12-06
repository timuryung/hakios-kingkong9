/* MT6789 bounded MCU ready-state test, after checked soc2_2 ROM RAM loading.
 * Vendor mtk_wcn_consys_hw_reg_ctrl / mt6789_pos_gen sequence, MT6631 co-clock.
 * No WMT function enable, WLAN firmware download, PDMA or network operation.
 * Caller backs up the ENTIRE 5 MiB EMI and restores only after reset is verified.
 */
#ifndef KINGKONG9_WIFI_MCU_H
#define KINGKONG9_WIFI_MCU_H
#include "kingkong9_wifi_power.h"
struct kwm_result {bool prepared,released,ready,reset_verified,restored;unsigned stage;uint32_t before[13],after[13],initial_com,com,pc,initial_pc;unsigned samples;uint32_t sample_ms[16],sample_com[16],sample_pc[16];};
static const uint64_t kwm_addresses[]={0x10001380,0x10001388,0x10001c14,
    0x180c1168,0x18002504,0x18002508,0x180c1240,0x180c1204,0x180c1200,
    0x180c1130,0x18002440,0x180c0284,0x1800701c};
/* CONSYS_REG_WRITE_OFFSET_RANGE(reg, value, reg_offset, value_offset, size):
 * vendor arguments (0,16,20) mean address >>16 in a 20-bit field, NOT >>20.
 * Confirmed in the phone's wmt_drv.ko: bfxil x19,x8,#16,#20 at c59c.
 */
static const uint32_t kwm_masks[]={0xfffff,0xfffff,0xffffffff,1,0xffffffff,0xffffffff,0x80,0xff01,0xffff,0x100,0xffffffff,0xf0000,0x80};
static const uint32_t kwm_values[]={0x7e00,0x1000,0,1,0xf0170000,0xf02a0000,0,0x600,0x708,0x100,0x90000002,0x40000,0};
static inline bool kwm_cycle_with_probe(struct kws_io *io,struct kwm_result *r,void (*probe)(struct kws_io *))
{
    volatile uint8_t *zero=(volatile uint8_t *)r;
    for(unsigned i=0;i<sizeof(*r);i++) zero[i]=0;
    r->stage=1;r->restored=true;r->reset_verified=(io->read(0x10007018)&0x1000)!=0;
    uint32_t en=0,status=0;
    if(!r->reset_verified) return false;
    if(!kws_read(io,0x1d88,&en)||!kws_read(io,0x1d96,&status)||!(en&1)||!(status&0x8000)) return true;
    r->initial_com=io->read(0x18002600);
    r->initial_pc=io->read(0x18007104);
    if(r->initial_com==0x1d1e) return true; /* Do not mistake a stale signature for execution. */
    r->stage=2;
    for(unsigned n=0;n<13;n++) {
        r->before[n]=io->read(kwm_addresses[n]);
        if(r->before[n]==0xffffffff) return true;
    }
    r->prepared=true;r->restored=false;r->stage=3;
    for(unsigned n=0;n<13;n++) {
        kwp_bits(io,kwm_addresses[n],kwm_masks[n],kwm_values[n]);
        if((io->read(kwm_addresses[n])&kwm_masks[n])!=kwm_values[n]) goto reset;
    }
    r->stage=4;r->reset_verified=false;
    kwp_rgu(io,0);
    if(io->read(0x10007018)&0x1000) goto reset;
    kwp_bits(io,0x1800701c,0x80,0x80);r->released=true;r->stage=5;
    {
        uint64_t start=io->ticks();
        for(unsigned n=0;n<200;n++) {
            r->com=io->read(0x18002600);
            if(n%16==0 && r->samples<16) {
                unsigned s=r->samples++;
                r->sample_ms[s]=(uint32_t)((io->ticks()-start)/io->ticks_per_ms);
                r->sample_com[s]=r->com;r->sample_pc[s]=io->read(0x18007104);
            }
            if(r->com==0x1d1e) {r->ready=true;break;}
            if(io->ticks()-start>=io->ticks_per_ms*1000) break;
            kws_delay(io,5000);
        }
    }
    r->pc=io->read(0x18007104);
    if(r->ready && probe) probe(io);
reset:
    /* Stop MCU before any saved RAM is restored, including the timeout path. */
    kwp_bits(io,0x1800701c,0x80,0);kwp_rgu(io,0x1000);kws_delay(io,100);
    r->reset_verified=(io->read(0x10007018)&0x1000)!=0 && !(io->read(0x1800701c)&0x80);
    if(!r->reset_verified) return false;
    r->restored=true;
    for(unsigned n=13;n>0;n--) kwp_bits(io,kwm_addresses[n-1],kwm_masks[n-1],r->before[n-1]);
    for(unsigned n=0;n<13;n++) {
        r->after[n]=io->read(kwm_addresses[n]);
        if((r->after[n]&kwm_masks[n])!=(r->before[n]&kwm_masks[n])) r->restored=false;
    }
    return r->restored;
}
static inline bool kwm_cycle(struct kws_io *io,struct kwm_result *r) {return kwm_cycle_with_probe(io,r,0);}
#endif
