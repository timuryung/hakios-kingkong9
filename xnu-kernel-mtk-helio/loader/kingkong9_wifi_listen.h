/* One receive-only survey, no SSID filters, no connection or data TX ring.
 * The outer WLAN cycle owns the backup, all power and final DMA shutdown.
 * RX0 reuses the retired TX3 payload buffers after firmware download.
 * Only aggregate counters leave this diagnostic. */
#ifndef KINGKONG9_WIFI_LISTEN_H
#define KINGKONG9_WIFI_LISTEN_H
#include "kingkong9_wifi_capability.h"
#include "../kernel/overlay/bsd/dev/mtk_wifi_scan.h"
#include "../kernel/overlay/bsd/dev/mtk_wifi_rx.h"
struct kwln_result {
    unsigned stage,error,sent,events,frames,beacons,channels,reported,done,rx0,rx1;
    uint32_t before[10],paused[10],bad;
    uint8_t packet[64+WF_SCAN_V2_BYTES],frame[3840];
};
static inline bool kwln_send(struct kws_io *io,struct kwln_result *r,unsigned cid,unsigned n)
{
    unsigned slot=(1+r->sent)%4, next=(slot+1)%4;
    uint64_t d=KWROM_RAM+0x200+slot*16, b=KWROM_RAM+0x9000+slot*4096;
    if(n>WF_SCAN_V2_BYTES || n%4 || kwrom_rd(io,0x43f8)!=slot || kwrom_rd(io,0x43fc)!=slot ||
       !(io->read(d+4)>>31) || (kwrom_rd(io,0x4208)&0x205)!=5)return false;
    uint8_t *p=r->packet;
    for(unsigned j=0;j<64;j++)p[j]=0;
    p[0]=(uint8_t)(64+n);p[1]=(64+n)>>8;p[3]=0x80;p[5]=0xa0;p[7]=2;
    p[32]=(uint8_t)(32+n);p[33]=(32+n)>>8;p[36]=cid;p[37]=0xa0;p[38]=1;p[39]=16+r->sent;p[42]=3;
    for(unsigned i=0;i<n+64;i+=4)io->write(b+i,kwr_le32(p+i));
    io->write(d,(uint32_t)b);io->write(d+8,0);io->write(d+12,0);
    io->write(d+4,((n+64)<<16)|(1u<<30));
    kwrom_wr(io,0x43f8,next);
    if(!kwrom_wait(io,0x43fc,0xffff,next,100000) || !(io->read(d+4)>>31))return false;
    r->sent++;return true;
}
static inline bool kwln_consume(struct kws_io *io,struct kwln_result *r,unsigned ring)
{
    unsigned slot=ring?r->rx1:r->rx0;
    uint64_t d=KWROM_RAM+(ring?0x100:0x300)+slot*16;
    uint64_t b=KWROM_RAM+(ring?0x5000:0x1000)+slot*4096;
    uint32_t flags=io->read(d+4);
    if(!(flags>>31))return false;
    unsigned n=(flags>>16)&0x3fff;
    if(io->read(d)!=b || n<20 || n>sizeof(r->frame)){r->error=7;return false;}
    for(unsigned i=0;i<n;i+=4){
        uint32_t w=io->read(b+i);
        for(unsigned j=0;j<4;j++)r->frame[i+j]=(uint8_t)(w>>(8*j));
    }
    io->write(d+4,3840u<<16);
    kwrom_wr(io,ring?0x4418:0x4408,slot);
    if(ring)r->rx1=(slot+1)%4;else r->rx0=(slot+1)%4;
    struct wf_rx_layout layout;
    struct wf_scan_report report;
    uint32_t size;
    if(wf_rx_event_length(r->frame,n,20,12,&size)){
        r->events++;
        if(r->frame[24]==0x0d && wf_scan_done(r->frame+32,size,1,&report)){
            r->channels=report.channels;r->reported=report.beacons;r->done=1;
        }
    }else{
        r->frames++;
        if(wf_rx_frame_layout(r->frame,n,20,&layout) && layout.count-layout.payload>=36 &&
            r->frame[layout.payload]==0x80)r->beacons++;
    }
    return true;
}
/* Check all ownership fields both while active and after a confirmed
 * stop. A busy controller cannot be treated as a quiescent snapshot. */
static inline unsigned kwln_guard(struct kws_io *io,uint32_t *out,bool stopped)
{
    static const unsigned offsets[]={0x4208,0x4334,0x4400,0x4404,0x4408,0x440c,0x4580,0x4304,0x4418,0x4204};
    unsigned problems=0;
    for(unsigned i=0;i<10;i++){
        uint32_t v=out[i]=kwrom_rd(io,offsets[i]);
        /* On this unit firmware enables only bit 29 of WPDMA_INT_MSK
         * after the first TX15 event. The transfer rings must remain
         * masked, and the quiescent snapshot must show all bits clear. */
        bool invalid=i==0?(stopped?((v&0x20f)!=0):((v&0x205)!=5)):
                     i==8?v>=4:i==9&&!stopped?(v&~(1u<<29))!=0:v!=0;
        if(invalid)problems|=1u<<i;
    }
    return problems;
}
static inline void kwln_run(struct kws_io *io,struct kwln_result *r,const struct kwcp_result *cap)
{
    if(!cap->verified || cap->error || cap->stage!=5 || !cap->configured || !cap->sent)return;
    r->stage=1;
    r->bad=kwln_guard(io,r->before,false);
    /* If any ring or control field is unexpected, wait briefly for an
     * idle snapshot. Never modify an unexpected ring or extension. */
    if(r->bad){
        kws_delay(io,1000);
        r->bad|=kwln_guard(io,r->paused,false)<<16;
        r->error=1;return;
    }
    uint32_t glo=r->before[0];
    kwrom_wr(io,0x4208,glo&~5u);
    if(!kwrom_wait(io,0x4208,15,0,100000)){r->error=2;return;}
    if(r->before[9]==(1u<<29) && kwrom_rd(io,0x4204)==(1u<<29))
        kwrom_wr(io,0x4204,0);
    r->bad=kwln_guard(io,r->paused,true)<<16;
    if(r->bad || r->before[8]!=r->paused[8] || r->paused[8]!=(cap->receive.rx+3)%4){r->error=1;return;}
    r->stage=2;r->rx1=cap->receive.rx;
    for(unsigned j=0;j<4;j++){
        uint64_t d=KWROM_RAM+0x300+j*16;
        io->write(d,(uint32_t)(KWROM_RAM+0x1000+j*4096));io->write(d+8,0);io->write(d+12,0);
        io->write(d+4,3840u<<16);
    }
    if(!kwrom_set(io,0x4400,KWROM_RAM+0x300,0xffffffff) ||
       !kwrom_set(io,0x4408,3,0xffffffff) || !kwrom_set(io,0x4404,4,0xffffffff) ||
       !kwrom_set(io,0x4208,(glo&~10u)|5,0x44001e75)){r->error=3;return;}
    r->stage=3;
    uint8_t *body=r->packet+64;
    for(unsigned j=0;j<12;j++)body[j]=0;
    if(!kwln_send(io,r,2,12)){r->error=4;return;}
    /* Local unicast address used only for this passive station context. */
    body[1]=1;body[4]=2;body[9]=1;body[10]=1;
    if(!kwln_send(io,r,0x11,12)){r->error=5;return;}
    if(!wf_scan_passive(body,WF_SCAN_V2_BYTES,1) || !kwln_send(io,r,3,WF_SCAN_V2_BYTES)){
        r->error=6;return;
    }
    r->stage=4;
    uint64_t start=io->ticks();
    while(!r->done && !r->error && io->ticks()-start<io->ticks_per_ms*8500 &&
          r->events+r->frames<8192){
        kwln_consume(io,r,0);
        if(!r->error)kwln_consume(io,r,1);
    }
    if(!r->done && !r->error)r->error=8;
    if(r->error)return;
    for(unsigned j=0;j<12;j++)body[j]=0;
    body[4]=2;body[9]=1;body[10]=1;
    if(!kwln_send(io,r,0x11,12)){r->error=9;return;}
    r->stage=5;
}
#endif
