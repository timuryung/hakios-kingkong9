#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_capability.h"
static uint32_t regs[0x8000/4],ram[0x10000/4];
#define REG(n) regs[(n)/4]
static unsigned fault,sent,recycled,writes;
static uint64_t now;
static uint64_t ticks(void){return now+=100;}
static uint32_t read32(uint64_t a) {
    assert(!(a&3));
    if(a>=KWROM_RAM && a<KWROM_RAM+sizeof(ram))return ram[(a-KWROM_RAM)/4];
    assert(a>=KWLS_BASE && a<KWLS_BASE+sizeof(regs));
    return REG(a-KWLS_BASE);
}
static void event(unsigned slot,unsigned seq) {
    uint8_t *p=(uint8_t *)ram+0x5000+slot*4096;
    p[0]=116;p[3]=0xe0;p[20]=96;p[23]=0xe0;p[24]=0xec;p[25]=seq;p[32]=3;
    p[36]=5;p[40]=20;p[44]=0x31;p[45]=0x66;
    p[64]=6;p[68]=24;p[72]=3;
    p[96]=8;p[100]=12;p[104]=1;p[105]=1;p[106]=1;
    if(fault==10)p[100]=13;
    if(fault==11)p[23]=0;
    ram[(0x104+16*slot)/4]=(1u<<31)|((fault==12?31u:116u)<<16);
}
static void write32(uint64_t a,uint32_t v) {
    writes++;assert(!(a&3));
    if(a>=KWROM_RAM && a<KWROM_RAM+sizeof(ram)){
        unsigned off=a-KWROM_RAM;
        assert((off>=0x200 && off<0x240) || (off>=0x9000 && off<0x9040) ||
               (off>=0x104 && off<=0x134 && off%16==4 && v==(3840u<<16)));
        ram[off/4]=v;return;
    }
    assert(a>=KWLS_BASE && a<KWLS_BASE+sizeof(regs));
    unsigned off=a-KWLS_BASE;
    assert(off==0x4208 || off==0x4334 || off==0x43f0 || off==0x43f8 ||
           off==0x43f4 || off==0x450c || off==0x601c || off==0x6010 ||
           (off>=0x6020 && off<=0x6058) || off==0x60d0 || off==0x4418);
    if(off==0x4208 && fault==4 && !(v&5))v|=10;
    if(off==0x6010 && fault==5)return;
    REG(off)=v;
    if(off==0x4418){assert(v==((2+recycled)%4));recycled++;}
    if(off!=0x43f8 || !v)return;
    assert(v==1 && !sent && REG(0x43f4)==4 && REG(0x43f0)==KWROM_RAM+0x200);
    assert((REG(0x4208)&517)==5 && REG(0x6010)==0xfffc0000 && REG(0x60d0)==0x11110000);
    assert(ram[128]==KWROM_RAM+0x9000 && ram[129]==0x40400000);
    uint8_t *p=(uint8_t *)ram+0x9000;
    assert(p[0]==64 && p[36]==0x8a && p[39]==15 && p[42]==3);
    sent++;
    if(fault==6)return;
    REG(0x43fc)=1;
    if(fault==7)return;
    ram[129]|=1u<<31;
    if(fault==8)return;
    event(fault==9?3:2,fault==13?14:15);
}
int main(void){
    struct kws_io io={read32,write32,ticks,1000};
    for(fault=0;fault<=16;fault++){
        memset(regs,0,sizeof(regs));memset(ram,0,sizeof(ram));
        now=sent=writes=recycled=0;
        struct kwrom_result rom={.verified=true,.backed_up=true,.dma_enabled=true,.queries=2};
        struct kwdl_result dl={.source_ok=true,.started=true,.ready=true,.configured=3,
          .dma_bytes=13824,.emi_bytes=683856,.stream={.sent=12,.received=4,.tx=2,.rx=2}};
        REG(0x4208)=0x44001a75;REG(0x4410)=KWROM_RAM+0x100;REG(0x4414)=4;
        REG(0x4418)=1;REG(0x4338)=REG(0x433c)=2;
        for(unsigned i=0;i<4;i++){
            ram[64+4*i]=KWROM_RAM+0x5000+i*4096;ram[65+4*i]=3840u<<16;
        }
        if(fault==1)dl.ready=false;
        if(fault==2)REG(0x453c)=1;
        if(fault==3)REG(0x43f4)=4;
        if(fault==9)event(2,8);
        if(fault==14)ram[72]+=4;
        if(fault==15)REG(0x4418)=2;
        if(fault==16)rom.stopped=true;
        struct kwcp_result r;
        kwcp_run(&io,&r,&rom,&dl);
        assert(r.verified==(fault==0 || fault==9));
        if(r.verified)assert(r.capability.product==0x6631 && r.capability.band5 &&
                            r.ignored==(fault==9) && recycled==1+r.ignored);
        if(fault==1 || fault==2 || fault==3 || fault==16)assert(!writes);
        if(fault==14 || fault==15)assert(r.error==9 && !sent);
        assert(now<4000000);
        printf("PASS capability transport %u\n",fault);
    }
}
