/* MT6789 / MT6366 / MT6631 supply-only diagnostic.
 * Vendor mt6789.c selects VCN18=1.8 V, VCN33_BT=3.3 V, OP_EN=3,
 * OP_CFG=2. No SPM, clocks, radio, EMI, VCN28 or VS2 writes here.
 * SWINF2 write format: WDATA=0x884, CMD=BIT(29)|register (PWRAP_CAP_ARB).
 * Sources and hardware evidence: kingkong9-assessment/wifi-bringup.
 */
#ifndef KINGKONG9_WIFI_SUPPLIES_H
#define KINGKONG9_WIFI_SUPPLIES_H
#include <stdint.h>
#include <stdbool.h>
struct kws_io {
    uint32_t (*read)(uint64_t);
    void (*write)(uint64_t,uint32_t);
    uint64_t (*ticks)(void);
    uint64_t ticks_per_ms;
};
struct kws_result {
    bool entered, powered, restored;
    unsigned stage, writes;
    uint32_t before[7], after[7], status18, status33;
};
#define KWS_BASE 0x10026000ULL
static const unsigned kws_regs[7]={0x1c58,0x1c5a,0x1c60,0x1d1c,0x1d1e,0x1d24,0x1e28};
static inline bool kws_allowed(unsigned reg,bool write)
{
#if defined(PROBE_WIFI_POWER)
    if(reg==0x788) return true; /* MT6366 XO_WCN, only in the power diagnostic. */
#endif
#if defined(PROBE_WIFI_MCU)
    if(!write && (reg==0x1d88 || reg==0x1d96)) return true;
#endif
    for(unsigned i=0;i<7;i++) if(reg==kws_regs[i]) return true;
    return !write && (reg==0xa || reg==0x1d2a || reg==0x1c66 || reg==0x1d2c);
}
static inline bool kws_wait(struct kws_io *io,unsigned state)
{
    uint64_t start=io->ticks();
    for(unsigned i=0;i<100000;i++) {
        uint32_t s=io->read(KWS_BASE+0x8a8);
        if(!(s&(1u<<15))) return false;
        if(((s>>1)&7)==state) return true;
        if(io->ticks()-start>=io->ticks_per_ms) break;
    }
    return false;
}
static inline void kws_delay(struct kws_io *io,unsigned us)
{
    uint64_t start=io->ticks(),duration=(io->ticks_per_ms*us+999)/1000;
    for(unsigned i=0;i<1000000 && io->ticks()-start<duration;i++) {}
}
static inline bool kws_idle(struct kws_io *io)
{
    uint32_t s=io->read(KWS_BASE+0x8a8);
    return (s&(1u<<15)) && ((s>>1)&7)==0;
}
static inline bool kws_read(struct kws_io *io,unsigned reg,uint32_t *value)
{
    if(!kws_allowed(reg,false) || !kws_idle(io)) return false;
    io->write(KWS_BASE+0x880,reg);
    if(!kws_wait(io,6)) return false;
    uint32_t v=io->read(KWS_BASE+0x894)&0xffff;
    io->write(KWS_BASE+0x8a4,1);
    if(!kws_wait(io,0) || v==0xffff) return false;
    *value=v;return true;
}
static inline bool kws_write(struct kws_io *io,struct kws_result *r,unsigned reg,uint32_t value)
{
    if(!kws_allowed(reg,true) || value>0xffff || !kws_idle(io)) return false;
    io->write(KWS_BASE+0x884,value);
    io->write(KWS_BASE+0x880,(1u<<29)|reg);
    r->writes++;
    uint32_t check=0;
    return kws_wait(io,0) && kws_read(io,reg,&check) && check==value;
}
static inline struct kws_result kws_cycle_with_probe(struct kws_io *io,void (*probe)(struct kws_io *))
{
    struct kws_result r;uint32_t id=0,wifi=0;
    /* Freestanding loader: do not emit a libc memset call. */
    volatile uint8_t *bytes=(volatile uint8_t *)&r;
    for(unsigned i=0;i<sizeof(r);i++) bytes[i]=0;
    r.restored=true;r.stage=1;
    /* Exact PMIC revision measured by wifi-state-v1; reject an active domain. */
    if(!io->ticks_per_ms || (io->read(0x1000616c)&2) || (io->read(0x10006170)&2) ||
       !kws_read(io,0xa,&id) || id!=0x6610 || !kws_read(io,0x1d2a,&wifi) || (wifi&1)) return r;
    for(unsigned i=0;i<7;i++) if(!kws_read(io,kws_regs[i],&r.before[i])) return r;
    if((r.before[0]&3) || (r.before[3]&3)) return r;
    r.entered=true;r.restored=false;
    /* All values beyond the documented fields remain unchanged. */
    const unsigned order[]={0,1,2,6,3,4,5};
    const uint32_t mask[]={3,3,3,3,3,3,0x300};
    const uint32_t bits[]={1,3,2,1,3,2,0x100};
    bool ok=true;
    for(unsigned n=0;n<7;n++) {
        unsigned i=order[n];r.stage=2+n;
        if(!kws_write(io,&r,kws_regs[i],(r.before[i]&~mask[i])|bits[i])) {ok=false;break;}
    }
    if(ok) {
        r.stage=9;kws_delay(io,1000);
        r.powered=kws_read(io,0x1c66,&r.status18) && kws_read(io,0x1d2c,&r.status33) &&
            (r.status18&0x8000) && (r.status33&0x8000);
        if(r.powered && probe) probe(io);
    }
    /* Disable VCN33 before changing its voltage; then wait vendor's 300 us
     * before disabling VCN18. Do not remove rails if the domain became active. */
    if((io->read(0x1000616c)&2) || (io->read(0x10006170)&2)) return r;
    const unsigned undo[]={3,4,5,6,0,1,2};
    for(unsigned n=0;n<7;n++) {
        if(n==4) kws_delay(io,300);
        unsigned i=undo[n];
        if(!kws_write(io,&r,kws_regs[i],r.before[i])) return r;
    }
    r.restored=true;
    for(unsigned i=0;i<7;i++) {
        if(!kws_read(io,kws_regs[i],&r.after[i]) || r.after[i]!=r.before[i]) r.restored=false;
    }
    return r;
}
static inline struct kws_result kws_cycle(struct kws_io *io) {return kws_cycle_with_probe(io,0);}
#endif
