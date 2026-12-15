"""Test the XNU command / event / scan pipeline with synthetic local fixtures."""
from pathlib import Path
import tempfile,subprocess
base=Path(__file__).resolve().parents[2]/'xnu-kernel-mtk-helio/kernel/overlay/bsd'
src=(base/'dev/mtk_wifi.c').read_text()
sta=(base/'sys/hakios_sta.h').read_text()
def get(a,b):
    at=src.index(a)
    return src[at:src.index(b,at)]
code=r"""
#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include "mtk_wifi_rx.h"
#include "mtk_wifi_scan.h"
#define HAKIOS_STA_ELEMENTS_MOST 1024
#define HAKIOS_NET_FRAME_MAX 2048
#define WF_WTBL_AP 0
#define WF_WTBL_BMC 1
#define WF_SLOT_SIZE 4096
#define WF_TX_CMD 1
#define WF_RX_DATA 0
#define WF_RX_EVENT 1
#define LCK_GRP_DECLARE(name,...) unsigned name __attribute__((unused))
#define LCK_MTX_DECLARE(name,...) unsigned name
#define lck_mtx_lock(p) assert(++*(p)==1)
#define lck_mtx_unlock(p) assert(--*(p)==0)
#define kalloc_data(n,f) calloc(1,n)
static uint32_t now;
static uint32_t wf_ms(void){return now;}
static void delay(unsigned m){now+=m/1000;}
static void hakios_host_keep_add(const char *fmt, ...){(void)fmt;}
static bool wf_kk9=true,wf_tx_ok;
static uint32_t wf_rxd_size=20;
static uint8_t wf_seq;
static struct {bool joined;uint8_t bssid[6];} wf_net;
static struct {unsigned wtbl,error,dropped_said,events;uint8_t last_eid[4];} wf_st;
"""+sta[sta.index('struct hakios_sta_bss {'):sta.index('};',sta.index('struct hakios_sta_bss {'))+2]+'\n'+get('#define CMD_ID_BASIC_CONFIG','/* what the joined network')+r"""
static void wf_rx_mgmt(const uint8_t *f,uint32_t n){(void)f;(void)n;assert(0);}
static void wf_rx_ethernet(const uint8_t *f,uint32_t n,bool p){(void)f;(void)n;(void)p;assert(0);}
static unsigned mode,seq,cmds,rx[2];
static bool wf_tx(unsigned ring,const uint8_t *b,uint32_t n){
    assert(ring==1 && wf_rx_u16(b)==n && b[37]==0xa0 && b[38]==1);
    cmds++;
    if(b[36]==17){
        assert(n==76 && b[65]==(cmds==1) && !wf_net.joined);
        return mode!=6 || cmds==1;
    }
    assert(b[36]==3 && n==1252 && !b[66] && b[67]==1);
    assert(b[64] && b[64]==(seq==255?1:seq+1));seq=b[64];
    for(unsigned i=72;i<n;i++)assert(!b[i]);
    return mode!=5;
}
static int wf_rx(unsigned ring,uint8_t *b,unsigned room,unsigned wait){
    assert(ring<=1 && room>=128 && !wait);
    unsigned i=rx[ring]++;
    memset(b,0,128);
    if((ring==0 && mode!=2 && i<2)||(ring==1 && mode==2 && i==0)){
        b[0]=65;b[2]=1;b[3]=0xe0;b[5]=1;b[20]=0x80;b[36]=2;
        b[56]=0;b[57]=4;memcpy(b+58,"test",4);b[62]=3;b[63]=1;b[64]=6;
        return 65;
    }
    if(!ring || mode==3 || i>(mode==1||mode==2?1:0))return -1;
    b[0]=44;b[3]=0xe0;b[20]=mode==4?64:24;b[23]=0xe0;b[24]=13;
    b[32]=mode==1&&i==0?0:seq;b[36]=11;b[40]=2;
    return 44;
}
"""+get('static uint8_t\nwf_cmd(', 'static bool\nwf_step14(')+get('static bool\nwf_bss_active(', 'static bool\nwf_step15(')+r"""
int main(void){
    wf_lock=1;
    for(unsigned k=0;k<512;k++){
        cmds=rx[0]=rx[1]=0;
        mode=k%8;
        wf_net.joined=mode==7;
        unsigned before=now;
        bool ok=wf_scan();
        assert(ok==(mode<3||mode==7));
        assert(cmds==(wf_net.joined?1:3) && wf_lock==1);
        if(mode==3||mode==4)assert(now-before==10000);
        if(ok){
            assert(wf_heard_count==1 && wf_heard[0].ssid_length==4 && !memcmp(wf_heard[0].ssid,"test",4));
            assert(wf_heard[0].frequency==2437);
        }
    }
    free(wf_heard);
    puts("PASS 512 simulated XNU scans including sequence wrap, RX0/RX1, duplicate, stale, joined, timeout and TX failures");
}
"""
with tempfile.TemporaryDirectory() as td:
    exe=Path(td)/'pipeline'
    subprocess.run(['gcc','-I',str(base/'dev'),'-x','c','-std=gnu11','-O2','-Wall','-Wextra','-Werror',
                    '-Wno-unused-variable','-fsanitize=address,undefined','-no-pie','-o',str(exe),'-'],input=code.encode(),check=True)
    subprocess.run([str(exe)],check=True)
