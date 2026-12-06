/* MT6789/G57 bounded power sequence, initially for an identify-and-restore test.
 * Never changes PLL frequency or regulator voltage. Vendor sequence/provenance:
 * kingkong9-assessment/gpu-bringup/reference-mt6789/{gpufreq_mt6789.c,
 * gpufreq_mt6789.h,clk-mt6789.c,mt6358-regulator.c,registers.h}.
 * Caller must restore on EVERY exit, including synchronous aborts.
 */
#ifndef KINGKONG9_GPU_POWER_H
#define KINGKONG9_GPU_POWER_H
#include "kingkong9_gpu_pmic.h"
#define KG_SPM 0x10006000ULL
#define KG_TOP 0x10000000ULL
#define KG_INFRA 0x10001000ULL
#define KG_PLL 0x1000c000ULL
#define KG_MFG 0x13fbf000ULL
#define KG_MALI 0x13000000ULL
#define KG_TOP_MASK 0x00870000u
struct kg_power {
    struct kg_io *io;
    uint32_t controls[4],top,protect[3],rail[2],mfg[6];
    uint32_t id,shaders,mmu,l2,tiler;
    unsigned stage,domains;
    bool prepared,mfg_saved,clock_touched,restoring,restored;
};
static const unsigned kg_mfg_offsets[]={0,0x20,0x24,0xb0,0xb4,0xf60};
static const unsigned kg_protect_read[]={0x220,0x250,0x710};
static const unsigned kg_protect_set[]={0x2a0,0x2a8,0x714};
static const unsigned kg_protect_clr[]={0x2a4,0x2ac,0x718};
static const unsigned kg_protect_ack[]={0x228,0x258,0x724};
static const uint32_t kg_protect_mask[]={3u<<21,1u<<21,0xe0};
static inline bool kg_wait_reg(struct kg_io *io,uint64_t a,uint32_t mask,uint32_t want)
{
    uint64_t start=io->ticks();
    for (unsigned i=0;i<10000;i++) {
        if ((io->read(a)&mask)==want) return true;
        if (io->ticks()-start>=io->timeout) break;
        io->delay_us(10);
    }
    return false;
}
static inline void kg_bits(struct kg_io *io,uint64_t a,uint32_t clear,uint32_t set)
{io->write(a,(io->read(a)&~clear)|set);}
static inline bool kg_top_set(struct kg_power *s,uint32_t value)
{
    struct kg_io *io=s->io;s->clock_touched=true;
    io->write(KG_TOP+0x58,KG_TOP_MASK);
    io->write(KG_TOP+0x54,value&KG_TOP_MASK);
    io->write(KG_TOP+4,1u<<18);
    return kg_wait_reg(io,KG_TOP+0x50,KG_TOP_MASK,value&KG_TOP_MASK);
}
static inline bool kg_domain_on(struct kg_power *s,unsigned d)
{
    struct kg_io *io=s->io;uint64_t a=KG_SPM+0x308+4*d;uint32_t mask=1u<<(d+2);
    s->domains|=1u<<d;s->stage=20+d*2;
    kg_bits(io,a,0,4);kg_bits(io,a,0,8);
    if (!kg_wait_reg(io,KG_SPM+0x16c,mask,mask) || !kg_wait_reg(io,KG_SPM+0x170,mask,mask)) return false;
    io->delay_us(100);
    kg_bits(io,a,16,0);kg_bits(io,a,2,0);kg_bits(io,a,0,1);
    s->stage++;kg_bits(io,a,256,0);
    return kg_wait_reg(io,a,4096,0);
}
static inline bool kg_domain_off(struct kg_power *s,unsigned d)
{
    struct kg_io *io=s->io;uint64_t a=KG_SPM+0x308+4*d;uint32_t mask=1u<<(d+2);
    kg_bits(io,a,0,256);
    if (!kg_wait_reg(io,a,4096,4096)) return false;
    kg_bits(io,a,0,2);kg_bits(io,a,0,16);kg_bits(io,a,1,0);
    kg_bits(io,a,4,0);kg_bits(io,a,8,0);
    if (!kg_wait_reg(io,KG_SPM+0x16c,mask,0) || !kg_wait_reg(io,KG_SPM+0x170,mask,0)) return false;
    s->domains&=~(1u<<d);return true;
}
static inline bool kg_bus_protect(struct kg_power *s)
{
    struct kg_io *io=s->io;
    const unsigned bank[]={1,2,0,2};const uint32_t mask[]={1u<<21,3u<<5,3u<<21,1u<<7};
    for (unsigned i=0;i<4;i++) {
        io->write(KG_INFRA+kg_protect_set[bank[i]],mask[i]);
        if (!kg_wait_reg(io,KG_INFRA+kg_protect_ack[bank[i]],mask[i],mask[i])) return false;
    }
    return true;
}
static inline void kg_bus_release(struct kg_io *io)
{
    io->write(KG_INFRA+0x718,1u<<7);io->write(KG_INFRA+0x2a4,3u<<21);
    io->write(KG_INFRA+0x718,3u<<5);io->write(KG_INFRA+0x2ac,1u<<21);
}
static inline bool kg_power_up(struct kg_power *s,struct kg_io *io)
{
    s->io=io;s->stage=1;
    uint32_t chip=0,vgpu=0,vsram=0,vgpu_status=0,vsram_status=0;
    if (kg_pmic_read(io,0xa,&chip) || (chip>>8)!=0x66 ||
        kg_pmic_read(io,0x1508,&s->rail[0]) || kg_pmic_read(io,0x1bc8,&s->rail[1]) ||
        kg_pmic_read(io,0x1526,&vgpu) || kg_pmic_read(io,0x1bf4,&vsram) ||
        kg_pmic_read(io,0x1520,&vgpu_status) || kg_pmic_read(io,0x1be4,&vsram_status)) return false;
    /* Native gpu-rails-v1 proves both supplies already on at boot. Decline if
     * this changes: this driver deliberately has NO PMIC write implementation. */
    if (!(s->rail[0]&s->rail[1]&vgpu_status&vsram_status&1)) return false;
    /* 390 MHz OPP measured in Android: 575 mV/750 mV. Accept a higher existing
     * voltage only within the vendor rail-difference limit; never set voltage. */
    vgpu=500000+(vgpu&127)*6250;vsram=500000+(vsram&127)*6250;
    if (vgpu<575000 || vgpu>900000 || vsram<750000 || vsram<vgpu || vsram-vgpu>200000) return false;
    s->stage=2;
    if ((io->read(KG_SPM+0x16c)|io->read(KG_SPM+0x170))&0x3c) return false;
    for (unsigned d=0;d<4;d++) {
        s->controls[d]=io->read(KG_SPM+0x308+4*d);
        if ((s->controls[d]&0x111f)!=0x1112) return false;
    }
    /* Reuse only the measured, enabled 390 MHz PLL. No blind PLL programming. */
    if (io->read(KG_PLL+0x26c)!=0x031e0000 || !(io->read(KG_PLL+0x268)&1) ||
        (io->read(KG_PLL+0x274)&3)!=1) return false;
    s->top=io->read(KG_TOP+0x50);
    for (unsigned i=0;i<3;i++) s->protect[i]=io->read(KG_INFRA+kg_protect_read[i]);
    s->prepared=true;s->stage=3;
    if (!kg_domain_on(s,0) || !kg_domain_on(s,1)) return false;
    kg_bus_release(io);
    s->stage=30;if (!kg_top_set(s,0)) return false; /* 26 MHz reference, ungated */
    if (!kg_domain_on(s,2) || !kg_domain_on(s,3)) return false;
    s->stage=31;if (!kg_top_set(s,1u<<18)) return false;
    s->stage=32;
    /* All domains are confirmed powered before MFG or Mali apertures are read. */
    for (unsigned i=0;i<6;i++) s->mfg[i]=io->read(KG_MFG+kg_mfg_offsets[i]);
    s->mfg_saved=true;
    io->write(KG_MFG+8,1);
    kg_bits(io,KG_MFG+0x20,0,0xfu<<22);kg_bits(io,KG_MFG+0xb0,0x700,1u<<19);
    kg_bits(io,KG_MFG+0xb4,0,16);kg_bits(io,KG_MFG+0x24,0,1);kg_bits(io,KG_MFG+0xf60,0,1);
    s->stage=40;
    s->id=io->read(KG_MALI);s->shaders=io->read(KG_MALI+0x100);
    s->mmu=io->read(KG_MALI+0x14);s->tiler=io->read(KG_MALI+0x110);s->l2=io->read(KG_MALI+0x120);
    if ((s->id>>16)!=0x9093 || s->shaders!=5 || !s->tiler || !s->l2) return false;
    s->stage=41;return true;
}
static inline bool kg_power_down(struct kg_power *s)
{
    if (!s->prepared) {
        /* A failed preflight may still own an unfinished PMIC read. */
        s->restored=s->io && kg_pmic_drain(s->io);
        return s->restored;
    }
    if (s->restoring) return false;
    s->restoring=true;struct kg_io *io=s->io;bool ok=true;
    /* This initial identify-only probe never submits GPU work. Later job users
     * must stop submissions/reset the GPU before calling this power teardown. */
    if (s->mfg_saved) {
        for (unsigned i=1;i<6;i++) io->write(KG_MFG+kg_mfg_offsets[i],s->mfg[i]);
        io->write(KG_MFG+(s->mfg[0]&1?4:8),1);
        for (unsigned i=0;i<6;i++) if (io->read(KG_MFG+kg_mfg_offsets[i])!=s->mfg[i]) ok=false;
        s->mfg_saved=false;
    }
    if (s->clock_touched && !kg_top_set(s,0)) ok=false;
    for (int d=3;d>=2;d--) if (s->domains&(1u<<d)) {if (!kg_domain_off(s,(unsigned)d)) ok=false;}
    if (s->clock_touched && !kg_top_set(s,s->top)) ok=false;
    if ((s->domains&2) && !(s->domains&12)) {
        if (kg_bus_protect(s)) {if (!kg_domain_off(s,1)) ok=false;}
        else ok=false;
    }
    if ((s->domains&1) && !(s->domains&~1u)) {if (!kg_domain_off(s,0)) ok=false;}
    if (!s->domains) {
        /* Restore the original owned bus-protection request bits, not a guessed
         * all-on state. Never modify other domains' request bits. */
        for (unsigned i=0;i<3;i++) {
            io->write(KG_INFRA+kg_protect_set[i],s->protect[i]&kg_protect_mask[i]);
            io->write(KG_INFRA+kg_protect_clr[i],~s->protect[i]&kg_protect_mask[i]);
            if (io->read(KG_INFRA+kg_protect_read[i])!=s->protect[i]) ok=false;
        }
    } else ok=false;
    for (unsigned d=0;d<4;d++) if (io->read(KG_SPM+0x308+4*d)!=s->controls[d]) ok=false;
    if ((io->read(KG_SPM+0x16c)|io->read(KG_SPM+0x170))&0x3c) ok=false;
    if (io->read(KG_TOP+0x50)!=s->top) ok=false;
    uint32_t value;
    for (unsigned i=0;i<2;i++) if (kg_pmic_read(io,i?0x1bc8:0x1508,&value) || value!=s->rail[i]) ok=false;
    s->restoring=false;s->restored=ok;if (ok) s->prepared=false;
    return ok;
}
#endif
