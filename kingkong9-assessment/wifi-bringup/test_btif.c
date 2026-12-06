/* Host tests of the exact PIO driver/parser, with failure and rollback paths. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_btif.h"
static unsigned scenario,tx_at,rx_at,rx_len;
static uint64_t now;
static uint32_t clock_reg,regs[6],saved[6];
static uint8_t tx[16],rx[128];
static unsigned wakes;
static uint64_t ticks(void) {return ++now;}
static int index_of(uint64_t a) {for(unsigned n=0;n<6;n++) if(a==KWB_BASE+kwb_offsets[n]) return (int)n;return -1;}
static uint32_t rd(uint64_t a)
{
    if(a==0x10001090) return clock_reg;
    if(a==0x18002600) return scenario==9?0:0x1d1e;
    assert(!(clock_reg&0x80000000));
    int n=index_of(a);if(n>=0) return regs[n];
    if(a==KWB_BASE+0x14) return (scenario==3?0:0x40)|((rx_at<rx_len || scenario==13)?1:0);
    assert(a==KWB_BASE && rx_at<rx_len);return rx[rx_at++];
}
static void wr(uint64_t a,uint32_t v)
{
    if(a==0x10001084) {assert(v==0x80000000);if(scenario!=1) clock_reg&=~v;return;}
    if(a==0x10001080) {assert(v==0x80000000);clock_reg|=v;return;}
    assert(!(clock_reg&0x80000000));
    if(a==KWB_BASE+8) {assert(v==0||v==2||v==4);return;}
    if(a==KWB_BASE+0x64) {assert(v<=1);wakes++;return;}
    int n=index_of(a);assert(n>=0);
    assert((v&~kwb_masks[n])==(saved[n]&~kwb_masks[n]));
    if(scenario==2 && n==4 && (v&255)==0x18) return;
    if(n==3) assert(!(v&3));
    regs[n]=v;
}
static void wr8(uint64_t a,uint8_t v)
{
    assert(a==KWB_BASE && !(clock_reg&0x80000000));
    assert(tx_at<11);tx[tx_at++]=v;
    if(tx_at!=11 || scenario==4) return;
    static const uint8_t frame[]={0x80,0x40,10,0,2,4,6,0,0,4,0x11,0,0,0,0,0};
    unsigned at=0;
    if(scenario==7) {rx[at++]=0x55;rx[at++]=0;rx[at++]=0x80;rx[at++]=0;rx[at++]=0;rx[at++]=0;}
    memcpy(rx+at,frame,sizeof(frame));rx_len=at+sizeof(frame);
    if(scenario==5) rx[at+10]=0xdb; /* wrong STP mode */
    if(scenario==6) rx[at+2]=65; /* oversized frame */
    if(scenario==8) rx_len=at+7; /* truncated */
    if(scenario==11) rx[at+1]=0; /* wrong task */
}
int main(void)
{
    static const uint8_t query[]={0x80,0x40,5,0,1,4,1,0,4,0,0};
    for(scenario=0;scenario<15;scenario++) {
        now=0;tx_at=rx_at=rx_len=wakes=0;clock_reg=scenario==10?0x12345:0x80012345;
        uint32_t initial[]={7,0x10,3,0x80,0x123400ff,0x100};
        if(scenario==12) initial[1]|=1;
        if(scenario==14) initial[3]|=3;
        memcpy(regs,initial,sizeof(regs));memcpy(saved,initial,sizeof(saved));
        struct kws_io io={rd,wr,ticks,1000};struct kwb_result r;
        kwb_cycle(&io,&r,wr8);
        assert(r.reply==(scenario==0 || scenario==7 || scenario==10));
        assert(r.restored && !memcmp(regs,saved,sizeof(regs)));
        assert(clock_reg==(scenario==10?0x12345:0x80012345));
        assert(now<300000 && tx_at<=11);
        if(tx_at) assert(tx_at==11 && !memcmp(tx,query,11));
        if(scenario==9 || scenario>=12) assert(!r.prepared && !wakes && !tx_at);
        printf("BTIF case %u PASS\n",scenario);
    }
    struct kwb_parser p={0};
    for(unsigned i=0;i<129;i++) kwb_feed(&p,0x55);
    assert(p.invalid && !p.matched);
    memset(&p,0,sizeof(p));
    for(unsigned i=0;i<17;i++) {kwb_feed(&p,0x80);kwb_feed(&p,0);kwb_feed(&p,0);kwb_feed(&p,0);}
    assert(p.invalid && !p.matched);
    puts("BTIF junk/frame limits PASS");
}
