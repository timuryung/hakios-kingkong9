/* MT6789 WLAN ROM-query candidate. No main firmware download.
 * Caller must provide successful, same-run WMT initialization and WLAN idle
 * baseline. Only TX3/RX1 use the first64KiB of reserved WLAN DMA memory.
 * Restore that RAM ONLY AFTER the enclosing CONN power cycle is fully off.
 * Backup0x208600000 is temporary loader RAM, NOT a persistent XNU allocation.
 */
#ifndef KINGKONG9_WIFI_WLAN_ROM_H
#define KINGKONG9_WIFI_WLAN_ROM_H
#include "kingkong9_wifi_wlan_state.h"
#include "kingkong9_wifi_wlan_protocol.h"
#define KWROM_RAM 0xbf000000ULL
#if defined(PROBE_WIFI_XNU_HANDOFF)
#if PROBE_WIFI_DMA_BACKUP_BYTES != 0x600000 || PROBE_WIFI_FW_BACKUP_BYTES != 0x500000
#error "The XNU handoff requires both complete radio backups"
#endif
#define KWROM_BACKUP PROBE_WIFI_DMA_BACKUP
#define KWROM_RAM_BYTES PROBE_WIFI_DMA_BACKUP_BYTES
#else
#define KWROM_BACKUP 0x208600000ULL
#define KWROM_RAM_BYTES 0x10000u
#endif
#define KWROM_SLOTS 4u
struct kwrom_result {
    bool entered,backed_up,dma_enabled,stopped,memory_restored,own_restored,verified;
    unsigned stage,error,queries;uint32_t own_before,glo_before,glo_after,interrupts,hvr,fvr;
    unsigned reply_bytes[2],reply_status[2];uint8_t replies[2][128];
};
static inline uint32_t kwrom_rd(struct kws_io *io,unsigned off) {return io->read(KWLS_BASE+off);}
static inline void kwrom_wr(struct kws_io *io,unsigned off,uint32_t v) {io->write(KWLS_BASE+off,v);}
static inline bool kwrom_set(struct kws_io *io,unsigned off,uint32_t value,uint32_t mask)
{kwrom_wr(io,off,value);return (kwrom_rd(io,off)&mask)==(value&mask);}
static inline bool kwrom_wait(struct kws_io *io,unsigned off,uint32_t mask,uint32_t want,unsigned us)
{
    uint64_t start=io->ticks();
    for(unsigned n=0;n<us/10+1;n++) {
        uint32_t v=kwrom_rd(io,off);
        if(v!=0xffffffff && (v&mask)==want) return true;
        if(io->ticks()-start>=((io->ticks_per_ms*us+999)/1000)) break;
        kws_delay(io,10);
    }
    return false;
}
static inline bool kwrom_hif_reset(struct kws_io *io)
{
    uint32_t old=kwrom_rd(io,0x4154);
    kwrom_wr(io,0x4154,old|1);
    if(!kwrom_wait(io,0x4154,0x10000,0x10000,20000)) return false;
    kwrom_wr(io,0x4100,0x20);kwrom_wr(io,0x4100,0x30);
    kwrom_wr(io,0x4154,old&~1u);
    return kwrom_wait(io,0x4208,15,0,100000);
}
static inline bool kwrom_query(struct kws_io *io,struct kwrom_result *r,unsigned index,uint32_t address,uint32_t *value)
{
    uint8_t packet[KWR_QUERY_BYTES];unsigned slot=index,seq=index+1;
    if(kwr_query(packet,sizeof(packet),(uint8_t)seq,address)!=KWR_QUERY_BYTES) return false;
    uint64_t tx=KWROM_RAM+0x1000+slot*0x1000,desc=KWROM_RAM+slot*16;
    for(unsigned n=0;n<sizeof(packet);n+=4) io->write(tx+n,kwr_le32(packet+n));
    io->write(desc,(uint32_t)tx);io->write(desc+8,0);io->write(desc+12,0);
    io->write(desc+4,(KWR_QUERY_BYTES<<16)|(1u<<30));
    /* Native write callback includes dsb sy before the next doorbell. */
    kwrom_wr(io,0x4338,slot+1);r->queries++;
    if(!kwrom_wait(io,0x433c,0xffff,slot+1,100000)) {r->error=6;return false;}
    uint64_t rxdesc=KWROM_RAM+0x100+slot*16;
    uint64_t began=io->ticks();uint32_t flags=0;
    for(unsigned n=0;n<10000;n++) {
        flags=io->read(rxdesc+4);if(flags&(1u<<31)) break;
        if(io->ticks()-began>=io->ticks_per_ms*1000) break;
        kws_delay(io,100);
    }
    if(!(flags&(1u<<31))) {r->error=7;return false;}
    unsigned bytes=(flags>>16)&0x3fff;r->reply_bytes[index]=bytes;
    if(bytes<36 || bytes>sizeof(r->replies[index])) {r->error=8;return false;}
    uint64_t rx=KWROM_RAM+0x5000+slot*0x1000;
    for(unsigned n=0;n<bytes;n+=4) {
        uint32_t word=io->read(rx+n);
        for(unsigned j=0;j<4 && n+j<bytes;j++) r->replies[index][n+j]=(uint8_t)(word>>(8*j));
    }
    r->reply_status[index]=kwr_reply(r->replies[index],bytes,(uint8_t)seq,address,value);
    if(r->reply_status[index]!=KWR_EVENT_OK) {r->error=9;return false;}
    io->write(rxdesc+4,3840u<<16);kwrom_wr(io,0x4418,slot);
    return true;
}
static inline void kwrom_probe_with_callback(struct kws_io *io,struct kwrom_result *r,const struct kwls_result *baseline,
                                             void (*callback)(struct kws_io *,const struct kwrom_result *))
{
    volatile uint8_t *z=(volatile uint8_t *)r;for(unsigned i=0;i<sizeof(*r);i++) z[i]=0;
    r->memory_restored=true;r->stopped=true;r->own_restored=true;r->stage=1;
    if(!baseline->owned || !baseline->restored || !baseline->idle || !baseline->rings_empty) return;
    r->own_before=kwrom_rd(io,0x7000);
    if(r->own_before==0xffffffff) return;
    r->entered=true;r->own_restored=false;kwrom_wr(io,0x7000,2);
    if(!kwls_wait(io,false)) {r->error=1;goto ownership;}
    r->glo_before=kwrom_rd(io,0x4208);
    if(r->glo_before&15) {r->error=2;goto ownership;}
    /* Vendor FWDL software index4 uses extension+0x4510 while the DMA ring
     * itself is hardware3. Also require HW3's upper address word to be zero:
     * these test buffers are below4GiB and must never inherit high address bits.
     */
    if(kwrom_rd(io,0x450c)) {r->error=2;goto ownership;}
    for(unsigned ring=0;ring<20;ring++) for(unsigned field=1;field<4;field++) {
        unsigned off=(ring<16?0x4300+ring*16:0x4400+(ring-16)*16)+field*4;
        if(kwrom_rd(io,off)) {r->error=2;goto ownership;}
    }
    r->stage=2;
    for(unsigned off=0;off<KWROM_RAM_BYTES;off+=4) io->write(KWROM_BACKUP+off,io->read(KWROM_RAM+off));
    for(unsigned off=0;off<KWROM_RAM_BYTES;off+=4)
        if(io->read(KWROM_BACKUP+off)!=io->read(KWROM_RAM+off)) {r->error=13;goto ownership;}
    r->backed_up=true;r->memory_restored=false;
    /* No RAM writes before every original word has been saved. */
    for(unsigned off=0;off<0x9000;off+=4) io->write(KWROM_RAM+off,0);
    r->stage=3;
    if(!kwrom_set(io,0x4204,0,0xffffffff) || !kwrom_hif_reset(io)) {r->error=3;goto stop;}
    kwrom_wr(io,0x420c,0xffffffff);
    if(kwrom_rd(io,0x433c) || kwrom_rd(io,0x441c)) {r->error=3;goto stop;}
    for(unsigned slot=0;slot<KWROM_SLOTS;slot++) {
        io->write(KWROM_RAM+slot*16+4,1u<<31);
        io->write(KWROM_RAM+0x100+slot*16,(uint32_t)(KWROM_RAM+0x5000+slot*0x1000));
        io->write(KWROM_RAM+0x104+slot*16,3840u<<16);
    }
    r->stage=4;
    const uint32_t settings[][2]={
        {0x4330,(uint32_t)KWROM_RAM},{0x4338,0},{0x4334,KWROM_SLOTS},{0x4510,0},
        {0x4410,(uint32_t)(KWROM_RAM+0x100)},{0x4418,KWROM_SLOTS-1},{0x4414,KWROM_SLOTS},{0x4584,0},
        {0x7008,1},{0x4224,0},{0x41f4,0x3c},{0x4260,0x20002},{0x4264,0x20002},{0x40a8,0x13}};
    for(unsigned i=0;i<sizeof(settings)/sizeof(settings[0]);i++)
        if(!kwrom_set(io,settings[i][0],settings[i][1],0xffffffff)) {r->error=4;goto stop;}
    if(!kwrom_set(io,0x4160,kwrom_rd(io,0x4160)|16,16)) {r->error=4;goto stop;}
    {
        uint32_t glo=(kwrom_rd(io,0x4208)&~((3u<<4)|(3u<<10)))|0x44001a75;
        r->stopped=false;r->dma_enabled=true;
        if(!kwrom_set(io,0x4208,glo,0x44001e75)) {r->error=5;goto stop;}
    }
    r->stage=5;
    if(!kwrom_query(io,r,0,KWR_HVR,&r->hvr)) goto stop;
    r->stage=6;
    if(!kwrom_query(io,r,1,KWR_FVR,&r->fvr)) goto stop;
    r->verified=r->hvr==0x8a00 && r->fvr==0x8a00;r->stage=7;
    if(!r->verified) r->error=10;
    if(r->verified && callback) callback(io,r);
stop:
    kwrom_wr(io,0x4204,0);kwrom_wr(io,0x4208,kwrom_rd(io,0x4208)&~5u);
    r->stopped=kwrom_wait(io,0x4208,15,0,100000);
    if(!r->stopped) r->stopped=kwrom_hif_reset(io);
    if(!r->stopped && !r->error) r->error=11;
    r->glo_after=kwrom_rd(io,0x4208);r->interrupts=kwrom_rd(io,0x4200);
ownership:
    if(r->stopped) {
        kwrom_wr(io,0x7000,r->own_before&1?1:2);
        r->own_restored=kwls_wait(io,(r->own_before&1)!=0);
        if(!r->own_restored && !r->error) r->error=12;
    }
    /* Enclosing MCU/reset/power-off runs next. Do not restore live DMA RAM. */
}
static inline void kwrom_probe(struct kws_io *io,struct kwrom_result *r,const struct kwls_result *baseline)
{kwrom_probe_with_callback(io,r,baseline,0);}
static inline bool kwrom_restore_ram(struct kws_io *io,struct kwrom_result *r)
{
    if(!r->backed_up) return true;
    if((io->read(0x1000616c)&2) || (io->read(0x10006170)&2)) return false;
    for(unsigned off=0;off<KWROM_RAM_BYTES;off+=4) io->write(KWROM_RAM+off,io->read(KWROM_BACKUP+off));
    r->memory_restored=true;
    for(unsigned off=0;off<KWROM_RAM_BYTES;off+=4)
        if(io->read(KWROM_RAM+off)!=io->read(KWROM_BACKUP+off)) r->memory_restored=false;
    return r->memory_restored;
}
#endif
