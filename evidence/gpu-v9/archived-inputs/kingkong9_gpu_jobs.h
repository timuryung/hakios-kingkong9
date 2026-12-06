/* G57/v9 fixed write-value jobs, confined to four private loader pages.
 * Register/reset protocol: Linux v6.12 panfrost_regs.h/panfrost_gpu.c.
 * Descriptor layout: pinned Mesa 25.0.7 src/panfrost/lib/genxml/v9.xml.
 * CPU MMU/data cache must be off. Never accepts an external job or address.
 */
#ifndef KINGKONG9_GPU_JOBS_H
#define KINGKONG9_GPU_JOBS_H
#include "kingkong9_gpu_power.h"
struct kg_jobs {
    unsigned stage,completed;
    uint32_t raw,status,fault,exception,word;
    bool touched,reset_ok,guards_ok;
};
static inline bool kg_gpu_reset(struct kg_io *io)
{
    io->write(KG_MALI+0x28,0);io->write(KG_MALI+0x1008,0);io->write(KG_MALI+0x2008,0);
    io->write(KG_MALI+0x24,256);io->write(KG_MALI+0x30,1);
    bool ok=kg_wait_reg(io,KG_MALI+0x20,256,256);
    if (!ok) {io->write(KG_MALI+0x30,2);ok=kg_wait_reg(io,KG_MALI+0x20,256,256);}
    if (ok) io->write(KG_MALI+0x24,0xffffffffu);
    return ok;
}
static inline bool kg_as_update(struct kg_io *io,uint64_t table,uint32_t config)
{
    if (!kg_wait_reg(io,KG_MALI+0x2428,1,0)) return false;
    io->write(KG_MALI+0x2400,(uint32_t)table);io->write(KG_MALI+0x2404,(uint32_t)(table>>32));
    io->write(KG_MALI+0x2408,0x88888888);io->write(KG_MALI+0x240c,0x88888888);
    io->write(KG_MALI+0x2430,config);io->write(KG_MALI+0x2434,0);
    io->write(KG_MALI+0x2418,1);
    return kg_wait_reg(io,KG_MALI+0x2428,1,0);
}
static inline bool kg_write_job(struct kg_power *s,struct kg_jobs *j,volatile uint32_t *page,uint64_t gpu,unsigned index)
{
    struct kg_io *io=s->io;
    for (unsigned i=0;i<1024;i++) page[i]=0;
    /* Valhall v9 reserves bit zero: unlike v7 it has no 32/64-bit flag. */
    page[4]=(2u<<1)|(1u<<16);page[8]=(uint32_t)(gpu+0x800);page[9]=(uint32_t)((gpu+0x800)>>32);
    page[10]=6;page[12]=0xc0ffee01u+index;
    page[511]=0x13579bdf;page[513]=0x2468ace0;page[1023]=0x5aa55aa5;
    __asm__ volatile("dsb sy" : : : "memory");
    io->write(KG_MALI+0x1004,0xffffffffu);io->write(KG_MALI+0x2004,0xffffffffu);
    io->write(KG_MALI+0x18c0,(uint32_t)gpu);io->write(KG_MALI+0x18c4,(uint32_t)(gpu>>32));
    io->write(KG_MALI+0x18d0,s->shaders);io->write(KG_MALI+0x18d4,0);
    io->write(KG_MALI+0x18d8,(3u<<8)|(3u<<12)|(8u<<16));
    io->write(KG_MALI+0x18e0,1);
    bool done=kg_wait_reg(io,KG_MALI+0x1000,0x20002,2);
    __asm__ volatile("dsb sy" : : : "memory");
    j->raw=io->read(KG_MALI+0x1000);j->status=io->read(KG_MALI+0x18a4);
    j->fault=io->read(KG_MALI+0x241c);j->exception=page[0];j->word=page[512];
    j->guards_ok=page[511]==0x13579bdf && page[513]==0x2468ace0 && page[1023]==0x5aa55aa5;
    return done && !j->fault && j->exception==1 && j->word==0xc0ffee01u+index && j->guards_ok;
}
static inline void kg_run_jobs(struct kg_power *s,struct kg_jobs *j,volatile uint64_t *ram)
{
    struct kg_io *io=s->io;j->stage=1;
    /* Measured G57: 48-bit VA, 40-bit PA. Test a 35-bit 4K address space. */
    if (s->mmu!=0x2830 || ((uint64_t)ram&4095)) return;
    j->touched=true;
    if (!kg_gpu_reset(io)) goto out;
    j->stage=2;io->write(KG_MALI+0x1a0,s->l2);
    if (!kg_wait_reg(io,KG_MALI+0x160,s->l2,s->l2)) goto out;
    j->stage=3;io->write(KG_MALI+0x180,s->shaders);
    if (!kg_wait_reg(io,KG_MALI+0x140,s->shaders,s->shaders)) goto out;
    j->stage=4;io->write(KG_MALI+0x190,s->tiler);
    if (!kg_wait_reg(io,KG_MALI+0x150,s->tiler,s->tiler)) goto out;
    j->stage=5;
    if (!kg_as_update(io,0,2) || !kg_write_job(s,j,(volatile uint32_t *)ram,(uint64_t)ram,0)) goto out;
    j->completed=1;j->stage=6;
    volatile uint64_t *top=ram+512,*mid=ram+1024,*leaf=ram+1536;
    for (unsigned i=512;i<2048;i++) ram[i]=0;
    top[0]=(uint64_t)mid|3;mid[0]=(uint64_t)leaf|3;
    leaf[256]=(uint64_t)ram|0x743; /* AF, inner-shareable, RW, page */
    __asm__ volatile("dsb sy" : : : "memory");
    if (!kg_as_update(io,(uint64_t)top,6u|(20u<<6)|(1u<<24)) ||
        !kg_write_job(s,j,(volatile uint32_t *)ram,0x100000,1)) goto out;
    j->completed=2;j->stage=7;
out:
    /* Keep all DMA memory reserved through reset AND domain shutdown. */
    j->reset_ok=kg_gpu_reset(io);
}
#endif
