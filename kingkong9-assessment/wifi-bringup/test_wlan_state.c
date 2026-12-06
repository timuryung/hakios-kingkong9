#include <assert.h>
#include <stdio.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_wlan_state.h"
static unsigned scenario,writes,reads,own,own_reads;static uint64_t ticks;
static uint64_t tick(void) {return ticks+=10;}
static uint32_t rd(uint64_t a)
{
    if(a==KWLS_LPCTL) {own_reads++;return scenario==2?0xffffffff:own;}
    assert(own==0);reads++;
    for(unsigned i=0;i<10;i++) if(a==KWLS_BASE+kwls_offsets[i]) return i==0 && scenario==4?5:0;
    assert(a>=KWLS_BASE+0x4300 && a<KWLS_BASE+0x4440 && a%4==0);
    return scenario==5 && a==KWLS_BASE+0x4354?8:0;
}
static void wr(uint64_t a,uint32_t v)
{
    assert(a==KWLS_LPCTL && (v==1 || v==2));writes++;
    if((scenario==3 && v==2) || (scenario==6 && v==1)) return;
    own=v==1;
}
int main(void)
{
    struct kws_io io={rd,wr,tick,1000};struct kwls_result r;
    for(scenario=0;scenario<7;scenario++) {
        writes=reads=own_reads=0;ticks=0;own=scenario==1?0:1;
        kwls_snapshot(&io,&r);
        assert(own_reads<25000);
        if(scenario==2) {assert(!r.entered && r.restored && !reads && !writes);}
        else if(scenario==3) {assert(r.entered && !r.owned && r.restored && !reads && writes==2 && own==1);}
        else {
            assert(r.entered && r.owned && reads==90 && writes==2);
            assert(r.idle==(scenario!=4));assert(r.rings_empty==(scenario!=5));
            assert(r.restored==(scenario!=6));
            if(scenario!=6) assert(own==(scenario!=1));
        }
        printf("PASS WLAN ownership scenario %u\n",scenario);
    }
}
