/* Bounded TX15 capability query after main firmware ready.
 * Caller MUST retain the ROM/download lifetime, including DMA stop, CONN
 * poweroff, full5MiB EMI and64KiB WLAN RAM restoration on EVERY exit.
 * No network configured. The caller owns the entire power/restore cycle.
 */
#ifndef KINGKONG9_WIFI_CAPABILITY_H
#define KINGKONG9_WIFI_CAPABILITY_H
#include "kingkong9_wifi_download.h"
#include "kingkong9_wifi_capability_protocol.h"
struct kwcp_result {
    bool entered, paused, configured, sent, verified;
    unsigned stage, error, ignored, reply_bytes;
    uint32_t glo_before, glo_running;
    struct kwcp_capability capability;
    struct kwds_stream receive;
    uint8_t reply[KWCP_MAX_RX];
};
static inline void kwcp_run(struct kws_io *io, struct kwcp_result *r,
                           const struct kwrom_result *rom, const struct kwdl_result *download)
{
    volatile uint8_t *zero=(volatile uint8_t *)r;
    for(unsigned i=0;i<sizeof(*r);i++)zero[i]=0;
    if(!rom->verified || rom->queries!=2 || rom->error || !rom->dma_enabled || rom->stopped || !rom->backed_up || rom->memory_restored ||
       !download->source_ok || !download->started || !download->ready || download->error ||
       download->configured!=3 || download->dma_bytes!=13824 || download->emi_bytes!=683856 ||
       download->stream.failed || download->stream.error || download->stream.sent!=12 || download->stream.received!=4 ||
       download->stream.tx!=2 || download->stream.rx!=2)return;
    r->entered=true;r->stage=1;
    r->glo_before=kwrom_rd(io,0x4208);
    if(r->glo_before==0xffffffff || (r->glo_before&5)!=5) {r->error=1;return;}
    for(unsigned off=0x43f0;off<=0x43fc;off+=4)
        if(kwrom_rd(io,off)) {r->error=2;return;}
    if(kwrom_rd(io,0x450c) || kwrom_rd(io,0x453c)) {r->error=2;return;}
    kwrom_wr(io,0x4208,r->glo_before&~5u);
    if(!kwrom_wait(io,0x4208,15,0,100000)) {r->error=3;return;}
    r->paused=true;r->stage=2;
    /* Never redirect a live or foreign RX ring. Startup events may already
     * occupy its descriptors. Preserve them and their hardware producer index. */
    if(kwrom_rd(io,0x4410)!=KWROM_RAM+0x100 || kwrom_rd(io,0x4414)!=4 ||
       kwrom_rd(io,0x4418)!=1 || kwrom_rd(io,0x4584) ||
       kwrom_rd(io,0x433c)!=2 || kwrom_rd(io,0x4338)!=2) {r->error=9;return;}
    for(unsigned i=0;i<4;i++) {
        uint64_t desc=KWROM_RAM+0x100+i*16;
        if(io->read(desc)!=KWROM_RAM+0x5000+i*0x1000 ||
           io->read(desc+8) || io->read(desc+12)) {r->error=9;return;}
        uint32_t flags=io->read(desc+4);
        if(!(flags>>31) && flags!=(3840u<<16)) {r->error=9;return;}
    }
    /* Distinct descriptors/buffers inside the existing64KiB backup.
     * RX1 retains its ring position after the sixth ROM/INIT reply.
     */
    for(unsigned off=0;off<64;off+=4)io->write(KWROM_RAM+0x200+off,0);
    for(unsigned slot=0;slot<4;slot++)io->write(KWROM_RAM+0x204+slot*16,1u<<31);
    const uint32_t rings[][2]={
        {0x4334,0},{0x43f0,(uint32_t)(KWROM_RAM+0x200)},
        {0x43f8,0},{0x43f4,4},{0x450c,0}};
    for(unsigned i=0;i<sizeof(rings)/sizeof(rings[0]);i++)
        if(!kwrom_set(io,rings[i][0],rings[i][1],0xffffffff)) {r->error=4;return;}
    uint32_t packet_max=kwrom_rd(io,0x601c);
    if(packet_max==0xffffffff) {r->error=4;return;}
    if(!kwrom_set(io,0x601c,(packet_max&~0x0fff0fffu)|0x00180001,0xffffffff) ||
       !kwrom_set(io,0x6010,0xfffc0000,0xffffffff)) {r->error=4;return;}
    for(unsigned group=0;group<15;group++)
        if(!kwrom_set(io,0x6020+group*4,group<2?0x0fff0003:0,0xffffffff)) {r->error=4;return;}
    if(!kwrom_set(io,0x60d0,0x11110000,0xffffffff)) {r->error=4;return;}
    r->glo_running=(r->glo_before&~((1u<<9)|10u))|5;
    if(!kwrom_set(io,0x4208,r->glo_running,0x44001e75)) {r->error=4;return;}
    r->configured=true;r->stage=3;
    uint8_t packet[64];
    if(kwcp_query(packet,sizeof(packet),15)!=64) {r->error=5;return;}
    for(unsigned off=0;off<64;off+=4)io->write(KWROM_RAM+0x9000+off,kwr_le32(packet+off));
    io->write(KWROM_RAM+0x200,(uint32_t)(KWROM_RAM+0x9000));
    io->write(KWROM_RAM+0x204,(64u<<16)|(1u<<30));
    kwrom_wr(io,0x43f8,1);r->sent=true;
    if(!kwrom_wait(io,0x43fc,0xffff,1,100000) || !(io->read(KWROM_RAM+0x204)&(1u<<31))) {
        r->error=5;return;
    }
    r->stage=4;
    r->receive.rx=download->stream.rx;
    r->receive.tx=download->stream.tx;
    r->receive.sent=download->stream.sent;
    r->receive.received=download->stream.received;
    uint64_t began=io->ticks();
    for(unsigned count=0;count<8;count++) {
        if(io->ticks()-began>=io->ticks_per_ms*3000) {r->error=6;return;}
        if(!kwds_receive(io,&r->receive,r->reply,sizeof(r->reply),&r->reply_bytes)) {r->error=6;return;}
        unsigned rx=kwr_le16(r->reply),event=kwr_le16(r->reply+20);
        if(rx<32 || rx>r->reply_bytes || event<12 || event>rx-20 ||
           (kwr_le16(r->reply+2)&0xe00f)!=0xe000 || kwr_le16(r->reply+22)!=0xe000) {
            r->error=7;return;
        }
        if(r->reply[24]!=0xec || r->reply[25]!=15) {r->ignored++;continue;}
        if(!kwcp_parse(r->reply,r->reply_bytes,15,&r->capability)) {r->error=8;return;}
        r->verified=true;r->stage=5;return;
    }
    r->error=6;
}
#endif
