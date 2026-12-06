#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_wlan_rom.h"
static uint32_t regs[0x8000/4],ram[KWROM_RAM_BYTES/4],backup[KWROM_RAM_BYTES/4],original[KWROM_RAM_BYTES/4];
static unsigned scenario,backup_writes,ram_writes,transactions,resets;static bool powered,cleanup,dma_started;static uint64_t counter;
static uint64_t tick(void) {return counter+=100;}
static uint32_t rd(uint64_t a)
{
    if(a==0x1000616c || a==0x10006170) return powered?2:0;
    if(a>=KWROM_RAM && a<KWROM_RAM+KWROM_RAM_BYTES) {assert(a%4==0);return ram[(a-KWROM_RAM)/4];}
    if(a>=KWROM_BACKUP && a<KWROM_BACKUP+KWROM_RAM_BYTES) {assert(a%4==0);return backup[(a-KWROM_BACKUP)/4];}
    assert(powered && a>=KWLS_BASE && a<KWLS_BASE+0x8000 && a%4==0);
    unsigned o=(unsigned)(a-KWLS_BASE);
    if(o==0x4208 && cleanup && (scenario==10 || (scenario==11 && resets<2))) return regs[o/4]|10;
    return regs[o/4];
}
static void dma(unsigned next)
{
    unsigned slot=next-1;assert(slot<2);transactions++;
    assert((regs[0x4208/4]&0x44001a75)==0x44001a75 && !regs[0x4204/4]);
    assert(regs[0x4330/4]==KWROM_RAM && regs[0x4334/4]==4 && !regs[0x450c/4] && !regs[0x4510/4]);
    assert(regs[0x4410/4]==KWROM_RAM+0x100 && regs[0x4414/4]==4 && !regs[0x4584/4]);
    for(unsigned i=0;i<16;i++) if(i!=3) assert(!regs[(0x4304+i*16)/4]);
    for(unsigned i=0;i<4;i++) if(i!=1) assert(!regs[(0x4404+i*16)/4]);
    uint32_t *d=ram+slot*4;unsigned tx=0x1000+slot*0x1000;
    assert(d[0]==KWROM_RAM+tx && d[1]==0x404c0000 && !d[2] && !d[3]);
    uint8_t *packet=(uint8_t *)ram+tx;
    assert(packet[0]==76 && packet[3]==0x80 && packet[5]==0xa0 && packet[7]==2);
    assert(packet[32]==44 && packet[36]==3 && packet[37]==0xa0 && packet[39]==next && packet[64]==0);
    uint32_t addr=kwr_le32(packet+68);assert(addr==(slot?0x80021004:0x80021000));
    if(scenario==5)return;
    regs[0x433c/4]=next;d[1]|=1u<<31;
    if(scenario==6)return;
    uint32_t *rxd=ram+(0x100+slot*16)/4;
    assert(rxd[0]==KWROM_RAM+0x5000+slot*0x1000 && rxd[1]==0x0f000000 && !rxd[2] && !rxd[3]);
    uint8_t event[36]={36,0,0,0xe0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,16,0,0,0xe0,2,0,0,0,0,0,0,0,0,0x8a,0,0};
    event[25]=(uint8_t)next;if(scenario==7)addr^=4;
    for(unsigned i=0;i<4;i++)event[28+i]=(uint8_t)(addr>>(8*i));
    if(scenario==9)event[33]=0x89;
    memcpy((uint8_t *)ram+0x5000+slot*0x1000,event,sizeof(event));
    rxd[1]=0x80000000|((scenario==8?31u:36u)<<16);regs[0x441c/4]=next;
}
static void wr(uint64_t a,uint32_t v)
{
    if(a>=KWROM_BACKUP && a<KWROM_BACKUP+KWROM_RAM_BYTES) {
        assert(powered && a%4==0);backup[(a-KWROM_BACKUP)/4]=v^(scenario==12 && a==KWROM_BACKUP?1u:0u);backup_writes++;return;
    }
    if(a>=KWROM_RAM && a<KWROM_RAM+KWROM_RAM_BYTES) {
        assert(a%4==0 && backup_writes==KWROM_RAM_BYTES/4);
        if(powered)assert(a<KWROM_RAM+0x9000);
        ram[(a-KWROM_RAM)/4]=v;ram_writes++;return;
    }
    assert(powered && a>=KWLS_BASE && a<KWLS_BASE+0x8000 && a%4==0);
    unsigned o=(unsigned)(a-KWLS_BASE);
    const unsigned allowed[]={0x7000,0x4204,0x4154,0x4100,0x420c,0x4330,0x4338,0x4334,0x4510,
        0x4410,0x4418,0x4414,0x4584,0x7008,0x4224,0x41f4,0x4260,0x4264,0x40a8,0x4160,0x4208};
    bool ok=false;for(unsigned i=0;i<sizeof(allowed)/sizeof(allowed[0]);i++)if(o==allowed[i])ok=true;assert(ok);
    if(o==0x7000) {assert(v==1 || v==2);if(scenario!=1 || v!=2)regs[o/4]=v==1;return;}
    assert(!regs[0x7000/4]);
    if(o==0x4154) {regs[o/4]=(v&1)?(scenario==3?1:0x10001):0;return;}
    if(o==0x4100 && v==0x30)resets++;
    if(o==0x420c) {assert(v==0xffffffff);regs[0x433c/4]=regs[0x441c/4]=0;return;}
    if(o==0x4330 && scenario==4)return;
    if(o==0x4208) {if(v&5)dma_started=true;else if(dma_started)cleanup=true;}
    regs[o/4]=v;
    if(o==0x4338 && v && (regs[0x4208/4]&5)==5)dma(v);
}
int main(void)
{
    struct kws_io io={rd,wr,tick,1000};struct kwls_result baseline={.owned=true,.restored=true,.idle=true,.rings_empty=true};
    for(scenario=0;scenario<14;scenario++) {
        memset(regs,0,sizeof(regs));memset(backup,0,sizeof(backup));regs[0x7000/4]=1;regs[0x4100/4]=0x30;
        for(unsigned i=0;i<KWROM_RAM_BYTES/4;i++)ram[i]=original[i]=0xa56319c7u^i;
        backup_writes=ram_writes=transactions=resets=0;counter=0;powered=true;cleanup=dma_started=false;
        if(scenario==2)regs[0x4354/4]=8;
        if(scenario==13)regs[0x450c/4]=1;
        struct kwrom_result r;kwrom_probe(&io,&r,&baseline);
        assert(r.verified==(scenario==0 || scenario==10 || scenario==11));
        if(scenario==0 || scenario==11)assert(r.stopped && r.own_restored && r.queries==2);
        if(scenario==10)assert(!r.stopped && !r.own_restored && r.error==11);
        if(scenario==12)assert(r.error==13 && r.own_restored);
        if(scenario==1 || scenario==2 || scenario==12 || scenario==13)assert(!r.backed_up && !ram_writes && !transactions);
        else {
            assert(r.backed_up && !r.memory_restored);
            unsigned writes=ram_writes;assert(!kwrom_restore_ram(&io,&r) && ram_writes==writes);
            assert(!memcmp((uint8_t *)ram+0x9000,(uint8_t *)original+0x9000,0x7000));
        }
        powered=false;assert(kwrom_restore_ram(&io,&r));assert(!memcmp(ram,original,sizeof(ram)));
        assert(counter<10000000);
        printf("PASS WLAN ROM scenario %u\n",scenario);
    }
}
