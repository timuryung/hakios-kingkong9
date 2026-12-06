/* Copy/readback/restore of validated soc2_2 RAM firmware only. MCU stays reset.
 * Payload and private backup addresses are bounded against live DT by builder.
 * The three destination windows are 0x7e000000, 0x7e170000, 0x7e2a0000.
 */
#ifndef KINGKONG9_WIFI_FIRMWARE_H
#define KINGKONG9_WIFI_FIRMWARE_H
#include "kingkong9_wifi_supplies.h"
struct kwf_image {uint64_t source,dest,bytes,hash;};
static const struct kwf_image kwf_images[]={
    {PROBE_WIFI_FW_SOURCE+PROBE_WIFI_FW0_OFFSET,0x7e000000,PROBE_WIFI_FW0_BYTES,PROBE_WIFI_FW0_HASH},
    {PROBE_WIFI_FW_SOURCE+PROBE_WIFI_FW1_OFFSET,0x7e170000,PROBE_WIFI_FW1_BYTES,PROBE_WIFI_FW1_HASH},
    {PROBE_WIFI_FW_SOURCE+PROBE_WIFI_FW2_OFFSET,0x7e2a0000,PROBE_WIFI_FW2_BYTES,PROBE_WIFI_FW2_HASH},
};
struct kwf_result {unsigned source_ok,backed_up,loaded;bool restored;uint64_t readback[3];};
static inline uint64_t kwf_hash(struct kws_io *io,uint64_t a,uint64_t bytes)
{
    uint64_t hash=0xcbf29ce484222325ULL;
    for(uint64_t i=0;i<bytes;i+=4) {
        uint32_t w=io->read(a+i);
        for(unsigned n=0;n<4;n++) {hash^=(w>>(8*n))&255;hash*=0x100000001b3ULL;}
    }
    return hash;
}
static inline void kwf_cycle_with_probe(struct kws_io *io,struct kwf_result *r,bool (*probe)(struct kws_io *))
{
    volatile uint8_t *zero=(volatile uint8_t *)r;
    for(unsigned i=0;i<sizeof(*r);i++) zero[i]=0;
    r->restored=true;
    if((io->read(0x10006304)&31)!=13 || !(io->read(0x10007018)&0x1000)) return;
    uint64_t total=0;
    for(unsigned n=0;n<3;n++) {
        const struct kwf_image *f=&kwf_images[n];
        if(!f->bytes || f->bytes%4 || f->bytes>0x100000 || f->dest<0x7e000000 || f->dest+f->bytes>0x7e500000 ||
           f->source<PROBE_WIFI_FW_SOURCE || f->source+f->bytes>PROBE_WIFI_FW_SOURCE+PROBE_WIFI_FW_BYTES) return;
        total+=f->bytes;
        if(total>PROBE_WIFI_FW_BACKUP_BYTES || kwf_hash(io,f->source,f->bytes)!=f->hash) return;
        r->source_ok++;
    }
    uint64_t at=0;
#if defined(PROBE_WIFI_MCU)
    if(PROBE_WIFI_FW_BACKUP_BYTES<0x500000) return;
    for(uint64_t i=0;i<0x500000;i+=4) io->write(PROBE_WIFI_FW_BACKUP+i,io->read(0x7e000000+i));
    r->backed_up=3;r->restored=false;
    /* Vendor coredump/control region reset, before MCU starts. */
    for(uint64_t i=0x88000;i<0x150000;i+=4) io->write(0x7e000000+i,0);
#else
    for(unsigned n=0;n<3;n++) {
        const struct kwf_image *f=&kwf_images[n];
        for(uint64_t i=0;i<f->bytes;i+=4) io->write(PROBE_WIFI_FW_BACKUP+at+i,io->read(f->dest+i));
        at+=f->bytes;r->backed_up++;
    }
#endif
    r->restored=false;
    for(unsigned n=0;n<3;n++) {
        const struct kwf_image *f=&kwf_images[n];
        for(uint64_t i=0;i<f->bytes;i+=4) io->write(f->dest+i,io->read(f->source+i));
        r->readback[n]=kwf_hash(io,f->dest,f->bytes);
        if(r->readback[n]!=f->hash) break;
        r->loaded++;
    }
    if(r->loaded==3 && probe && !probe(io)) return;
#if defined(PROBE_WIFI_WLAN_DOWNLOAD)
    /* N9 may still execute main firmware after the connectivity MCU resets.
     * Restore its EMI only after the outer CONN power cycle is fully off.
     */
    return;
#endif
    at=0;r->restored=true;
#if defined(PROBE_WIFI_MCU)
    (void)at;
    for(uint64_t i=0;i<0x500000;i+=4) io->write(0x7e000000+i,io->read(PROBE_WIFI_FW_BACKUP+i));
    for(uint64_t i=0;i<0x500000;i+=4) if(io->read(0x7e000000+i)!=io->read(PROBE_WIFI_FW_BACKUP+i)) r->restored=false;
#else
    for(unsigned n=0;n<3;n++) {
        const struct kwf_image *f=&kwf_images[n];
        for(uint64_t i=0;i<f->bytes;i+=4) io->write(f->dest+i,io->read(PROBE_WIFI_FW_BACKUP+at+i));
        for(uint64_t i=0;i<f->bytes;i+=4) if(io->read(f->dest+i)!=io->read(PROBE_WIFI_FW_BACKUP+at+i)) r->restored=false;
        at+=f->bytes;
    }
#endif
}
#if defined(PROBE_WIFI_WLAN_DOWNLOAD)
static inline bool kwf_restore_after_poweroff(struct kws_io *io,struct kwf_result *r)
{
    if(!r->backed_up)return true;
    if((io->read(0x1000616c)&2) || (io->read(0x10006170)&2))return false;
    for(uint64_t i=0;i<0x500000;i+=4)io->write(0x7e000000+i,io->read(PROBE_WIFI_FW_BACKUP+i));
    r->restored=true;
    for(uint64_t i=0;i<0x500000;i+=4)
        if(io->read(0x7e000000+i)!=io->read(PROBE_WIFI_FW_BACKUP+i))r->restored=false;
    return r->restored;
}
#endif
static inline void kwf_cycle(struct kws_io *io,struct kwf_result *r) {kwf_cycle_with_probe(io,r,0);}
#endif
