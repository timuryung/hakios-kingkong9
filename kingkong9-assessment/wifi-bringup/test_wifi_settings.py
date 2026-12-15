"""Test Apple80211 power and scan requests with the real station queue, offline."""
from pathlib import Path
import subprocess,tempfile
base=Path(__file__).resolve().parents[2]/'xnu-kernel-mtk-helio/kernel/overlay/bsd'
a=(base/'dev/hakios_apple80211.c').read_text()
s=(base/'dev/hakios_sta.c').read_text()
def part(src,start,end):
    i=src.index(start)
    return src[i:src.index(end,i)]
code=r"""
#include <assert.h>
#include <stdlib.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
#include <errno.h>
#include "sys/hakios_sta.h"
#define __unused __attribute__((unused))
#define LCK_GRP_DECLARE(n,...) unsigned n
#define LCK_MTX_DECLARE(n,...) unsigned n
#define lck_mtx_lock(p) assert(++*(p)==1)
#define lck_mtx_unlock(p) assert(--*(p)==0)
#define lck_mtx_sleep(p,...) do { lck_mtx_unlock(p); return; } while(0)
#define kalloc_data(n,f) calloc(1,n)
#define kfree_data(p,n) free(p)
#define thread_wakeup(p) ((void)0)
#define USER_ADDR_NULL NULL
#define copyin(p,q,n) (memcpy((q),(p),(n)),0)
#define copyout(p,q,n) copyin(p,q,n)
typedef int wait_result_t;
static int power=-1,completed;
static void hakios_apple80211_event(enum hakios_sta_event ev,int status){
    if(ev==HAKIOS_STA_POWER) power=status;
    if(ev==HAKIOS_STA_SCAN_DONE) {assert(!status);completed++;}
}
static unsigned apple80211_lock;
struct apple80211req { int req_type,req_val; unsigned req_len; void *req_data; };
static int set_join(const struct apple80211req *r,char *s,size_t n) {abort();}
static int hakios_sta_ask_leave(void) {abort();}
""" + part(s,'#define HEARD_MOST','/* ---- the station side')+part(s,'bool\nhakios_sta_present','int\nhakios_sta_ask_join_standing')+part(s,'bool\nhakios_sta_heard','bool\nhakios_sta_address')+part(a,'#define CHANNEL_20MHZ','/* ASSOCIATE (20)')+part(a,'static unsigned result_next','static int\nset_join')+part(a,'static int\nset(','/* ---- events')+r"""
static int radio_on(bool on){return 0;}
static int listen(const struct hakios_sta_scan *scan){
    assert(scan->passive && scan->frequency_count==2);
    assert(scan->frequencies[0]==2437 && scan->frequencies[1]==5180);
    return 0;
}
static void results(void (*each)(const struct hakios_sta_bss *,void *),void *ctx){
    struct hakios_sta_bss b={.ssid="test",.ssid_length=4,.frequency=2437,.rssi=-57};
    each(&b,ctx); b.frequency=5180;each(&b,ctx);
}
static void state(struct hakios_sta_state *s){s->phase=HAKIOS_STA_IDLE;}
int main(void){
    static const struct hakios_sta_ops ops={.power=radio_on,.state=state,.scan=listen,.heard=results};
    uint32_t words[6]={1,1,1};
    char description[200];
    struct apple80211req p={19,0,sizeof(words),words};
    struct apple80211_scan_request scan={.scan_type=2,.channel_count=2};
    channel_fill(&scan.channels[0],2437,0);channel_fill(&scan.channels[1],5180,0);
    struct apple80211req r={10,0,sizeof(scan),&scan};
    struct apple80211_scan_result item={0};
    struct apple80211req read={11,0,sizeof(item),&item};
    assert(sizeof(scan)==5456 && sizeof(item)==1164);
    assert(set(&p,description,sizeof(description))==ENXIO);
    assert(set(&r,description,sizeof(description))==EBUSY);
    heard=calloc(HEARD_MOST,sizeof(*heard));assert(heard);
    sta_ops=&ops;
    for (unsigned i=0;i<32;++i) {
        for(int on=0;on<2;++on) {
            words[2]=on;
            assert(!set(&p,description,sizeof(description)));
            sta_runs(NULL,0);
            words[2]=99;
            assert(!get(&p) && words[2]==(unsigned)on && power==on);
            assert(set(&r,description,sizeof(description))==(on?0:ENETDOWN));
        }
        sta_runs(NULL,0);
        assert(completed==(int)i+1 && !hakios_sta_busy());
        assert(!get(&read) && item.channel.channel==6 && item.ssid_length==4);
        assert(!get(&read) && item.channel.channel==36);
        assert(get(&read)==EIO);
    }
    assert(!set(&r,description,sizeof(description)));
    words[2]=0;assert(!set(&p,description,sizeof(description)));
    sta_runs(NULL,0);assert(!power && completed==32);
    free(heard);
    puts("PASS 32 Apple80211 off/on cycles, dual-band results, queue cancellation and pre-attach handling");
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe=Path(tmp)/'settings'
    subprocess.run(['gcc','-I',str(base),'-x','c','-std=gnu11','-O2','-Wall','-Werror','-Wno-format',
                    '-Wno-unused-variable','-fsanitize=address,undefined','-no-pie','-o',str(exe),'-'],input=code.encode(),check=True)
    subprocess.run([str(exe)],check=True)
