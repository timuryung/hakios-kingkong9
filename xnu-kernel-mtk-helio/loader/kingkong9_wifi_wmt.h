/* Bounded mandatory-to-full STP negotiation, without RF/WLAN commands.
 * Prerequisite: mandatory query already verified, exclusive idle BTIF PIO.
 * I/O callbacks must honor deadlines. Loader resets MCU after the test.
 */
#ifndef KINGKONG9_WIFI_WMT_H
#define KINGKONG9_WIFI_WMT_H
#include "kingkong9_wifi_btif.h"
#include "kingkong9_wifi_stp.h"
struct kwmt_io {
    bool (*send)(const uint8_t *,unsigned); /* bounded TX, complete or false */
    int (*read)(unsigned); /* byte or -1, waiting at most the given usec */
    void (*delay_us)(unsigned);
};
struct kwmt_result {unsigned stage,rx_count,full_rx_offset,acks,duplicates;bool full_verified;uint8_t rx[128];};
static inline bool kwmt_record(struct kwmt_result *r,uint8_t b,unsigned maximum)
{
    if(r->rx_count<sizeof(r->rx)) r->rx[r->rx_count]=b;
    return ++r->rx_count<=maximum;
}
static inline bool kwmt_equal(const uint8_t *a,const uint8_t *b,unsigned n)
{for(unsigned i=0;i<n;i++) if(a[i]!=b[i]) return false;return true;}
static inline void kwmt_negotiate_with_probe(struct kwmt_io *io,struct kwmt_result *r,void (*probe)(struct kwmt_io *,struct kwst_parser *))
{
    volatile uint8_t *zero=(volatile uint8_t *)r;
    for(unsigned n=0;n<sizeof(*r);n++) zero[n]=0;
    static const uint8_t set[]={0x80,0x40,9,0,1,4,5,0,3,0xdb,0x0e,0x68,1,0,0};
    static const uint8_t set_reply[]={2,4,2,0,0,3};
    static const uint8_t query[]={1,4,1,0,4};
    static const uint8_t full_reply[]={2,4,6,0,0,4,0xdb,0x0e,0x68,1};
    r->stage=1;if(!io->send(set,sizeof(set))) return;
    struct kwb_parser mand;volatile uint8_t *mz=(volatile uint8_t *)&mand;
    for(unsigned n=0;n<sizeof(mand);n++) mz[n]=0;
    bool switched=false;
    for(unsigned budget=0;budget<5000;budget++) {
        int byte=io->read(100);if(byte<0) continue;
        if(!kwmt_record(r,(uint8_t)byte,512)) return;
        unsigned frames=mand.frames;kwb_feed(&mand,(uint8_t)byte);
        if(mand.invalid) return;
        if(mand.frames!=frames && mand.task==4 && mand.length==sizeof(set_reply) &&
           kwmt_equal(mand.body,set_reply,sizeof(set_reply))) {switched=true;break;}
    }
    if(!switched) return;
    r->stage=2;io->delay_us(10000);
    struct kwst_parser full;kwst_init(&full);
    uint8_t frame[KWS_STP_ROOM+6];
    unsigned length=kwst_encode(frame,sizeof(frame),0,7,4,query,sizeof(query));
    if(!io->send(frame,length)) return;
    r->stage=3;r->full_rx_offset=r->rx_count;
    for(unsigned budget=0;budget<5000;budget++) {
        int byte=io->read(100);if(byte<0) continue;
        if(!kwmt_record(r,(uint8_t)byte,1024)) return;
        enum kwst_event e=kwst_feed(&full,(uint8_t)byte);
        if(e==KWST_ERROR) return;
        if(e!=KWST_DATA && e!=KWST_DUPLICATE) continue;
        length=kwst_encode(frame,sizeof(frame),0,full.ack,0,0,0);
        if(!io->send(frame,length)) return;
        r->acks++;
        if(e==KWST_DUPLICATE) {r->duplicates++;continue;}
        if(full.task==4 && full.peer_ack==0 && full.length==sizeof(full_reply) && kwmt_equal(full.body,full_reply,sizeof(full_reply))) {
            r->stage=4;r->full_verified=true;if(probe) probe(io,&full);return;
        }
    }
}
static inline void kwmt_negotiate(struct kwmt_io *io,struct kwmt_result *r)
{kwmt_negotiate_with_probe(io,r,0);}
#endif
