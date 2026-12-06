/* Unintegrated MT6631 main WLAN download, only inside a proven ROM DMA lifetime.
 * Requires exact phone firmware and an enclosing full CONN EMI backup/reset.
 * Never called by the current ROM-only image. Does not configure a network.
 */
#ifndef KINGKONG9_WIFI_DOWNLOAD_H
#define KINGKONG9_WIFI_DOWNLOAD_H
#include "kingkong9_wifi_download_stream.h"
#include "kingkong9_wifi_download_protocol.h"
#define KWDL_PAYLOAD_BYTES 697680u
#define KWDL_PAYLOAD_FNV 0x6c4b2e1d59415bf5ULL
#define KWDL_READY 0x180c1140ULL
struct kwdl_result {
    bool entered,source_ok,started,ready;
    unsigned configured,dma_bytes,emi_bytes,stage,error;
    uint32_t ready_before,ready_after;
    uint64_t source_hash;
    struct kwds_stream stream;
    unsigned reply_bytes[4];uint8_t status[4],replies[4][128];
};
static inline bool kwdl_ack(struct kws_io *io,struct kwdl_result *r,unsigned index,uint8_t sequence)
{
    if(!kwds_receive(io,&r->stream,r->replies[index],128,&r->reply_bytes[index])){r->error=3;return false;}
    if(!kwdl_status(r->replies[index],r->reply_bytes[index],sequence,1,&r->status[index])){r->error=4;return false;}
    if(r->status[index]){r->error=5;return false;}return true;
}
static inline bool kwdl_send(struct kws_io *io,struct kwdl_result *r,const uint8_t *packet,unsigned bytes)
{
    if(!bytes || !kwds_send(io,&r->stream,packet,bytes)){r->error=2;return false;}return true;
}
static inline void kwdl_run(struct kws_io *io,struct kwdl_result *r,const struct kwrom_result *rom,
                           uint64_t source,bool full_emi_backup_ready)
{
    volatile uint8_t *zero=(volatile uint8_t *)r;for(unsigned i=0;i<sizeof(*r);i++)zero[i]=0;
    for(unsigned i=0;i<4;i++)r->status[i]=0xff;
    if(!full_emi_backup_ready || !rom->verified || !rom->dma_enabled || rom->stopped || rom->queries!=2 ||
       !rom->backed_up || rom->memory_restored || source<0x200000000ULL ||
       source>0x300000000ULL-KWDL_PAYLOAD_BYTES || source%4)return;
    r->entered=true;r->stage=1;
    uint64_t hash=0xcbf29ce484222325ULL;
    for(unsigned i=0;i<KWDL_PAYLOAD_BYTES;i+=4){
        uint32_t w=io->read(source+i);
        for(unsigned j=0;j<4;j++){hash^=(w>>(8*j))&255;hash*=0x100000001b3ULL;}
    }
    r->source_hash=hash;if(hash!=KWDL_PAYLOAD_FNV){r->error=1;return;}r->source_ok=true;
    r->ready_before=io->read(KWDL_READY);
    if(r->ready_before==0xffffffff || (r->ready_before&6)==6){r->error=6;return;}
    kwds_after_rom(&r->stream);
    uint8_t packet[2112],data[2048];uint8_t sequence=2;
    const unsigned offsets[]={0,3728,4000},lengths[]={3728,272,9824};
    for(unsigned region=0;region<3;region++){
        r->stage=2+region;
        unsigned bytes=kwdl_config(packet,sizeof(packet),++sequence,region);
        if(!kwdl_send(io,r,packet,bytes) || !kwdl_ack(io,r,region,sequence))return;
        r->configured++;
        for(unsigned off=0;off<lengths[region];off+=2048){
            unsigned chunk=lengths[region]-off;if(chunk>2048)chunk=2048;
            for(unsigned i=0;i<chunk;i+=4){
                uint32_t w=io->read(source+offsets[region]+off+i);
                for(unsigned j=0;j<4;j++)data[i+j]=(uint8_t)(w>>(8*j));
            }
            bytes=kwdl_data(packet,sizeof(packet),++sequence,data,chunk);
            if(!kwdl_send(io,r,packet,bytes))return;r->dma_bytes+=chunk;
        }
    }
    r->stage=5;
    const unsigned emi_offsets[]={13824,534288},emi_lengths[]={520464,163392};
    const uint64_t destinations[]={0x7e2f0000ULL,0x7e386000ULL};
    for(unsigned region=0;region<2;region++){
        for(unsigned off=0;off<emi_lengths[region];off+=4)
            io->write(destinations[region]+off,io->read(source+emi_offsets[region]+off));
        for(unsigned off=0;off<emi_lengths[region];off+=4)
            if(io->read(destinations[region]+off)!=io->read(source+emi_offsets[region]+off)){r->error=7;return;}
        r->emi_bytes+=emi_lengths[region];
    }
    r->stage=6;
    unsigned bytes=kwdl_start(packet,sizeof(packet),++sequence);
    if(!kwdl_send(io,r,packet,bytes) || !kwdl_ack(io,r,3,sequence))return;
    r->started=true;r->stage=7;
    uint64_t start=io->ticks();
    for(unsigned i=0;i<20000;i++){
        r->ready_after=io->read(KWDL_READY);
        if(r->ready_after!=0xffffffff && (r->ready_after&6)==6){r->ready=true;r->stage=8;return;}
        if(io->ticks()-start>=io->ticks_per_ms*2000)break;
        kws_delay(io,100);
    }
    r->error=8;
}
#endif
