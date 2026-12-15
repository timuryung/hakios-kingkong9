"""Exercise actual XNU adoption code against private simulated register and DMA windows."""
from pathlib import Path
import re,subprocess,tempfile
src=(Path(__file__).resolve().parents[2]/'xnu-kernel-mtk-helio/kernel/overlay/bsd/dev/mtk_wifi.c').read_text()
def section(start,end):
    at=src.index(start)
    return src[at:src.index(end,at)]
defs='\n'.join(re.findall(r'^#define (?:WF_|WPDMA_|GLO_|SW_|CONN_HIF_ON_|HAKIOS_WIFI_DMA_PHYS)[^\n]+',src,re.M))
code=r'''
#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <string.h>
#include <stdio.h>
typedef uintptr_t vm_offset_t;
struct board {struct {uint32_t wifi_dma;} connsys;};
static const struct board *hakios_board(void){assert(0);return 0;}
static uint32_t regs[0x100000/4], memory[0x600000/4];
static uint32_t wf_rxd_size,wf_seq;
static uint8_t wf_address[6];
static uintptr_t wf_csr,wf_dma;
static bool wf_kk9,wf_up,wf_net_made;
static unsigned writes,drop;
static void mtk_wifi_net_early(void){wf_net_made=true;}
''' +defs+'\n'+section('enum { WF_TX_DATA','static uint32_t\nwf_ms').replace(
    'static const uint32_t wf_tx_hw','const uint32_t wf_tx_hw').replace(
    'static const uint32_t wf_tx_sw','const uint32_t wf_tx_sw')+r'''
static uint32_t wf_rd(uint32_t a){
    if(a==SW_SYNC0)a=0xc1140;
    assert(a<sizeof regs && a%4==0);return regs[a/4];
}
static void wf_wr(uint32_t a,uint32_t value){
    assert(a==0x4208 || (a>=0x4300&&a<=0x4308) || (a>=0x4400&&a<=0x4408));
    writes++;
    if(a!=drop)regs[a/4]=value;
}
''' +section('static volatile uint32_t *\nwf_desc','/* the rings, as halWpdmaInitRing')+section(
    'bool mtk_wifi_adopt_mt6789','/* After WMT').replace('__asm__ volatile ("dsb sy" ::: "memory");','')+r'''
int main(void){
    uint8_t mac[]={2,1,2,3,4,5};
    for(unsigned trial=0;trial<14;trial++){
        memset(memory,0,sizeof memory);memset(regs,0,sizeof regs);
        wf_csr=wf_dma=0;wf_net_made=wf_kk9=false;writes=drop=0;
        regs[0xc1140/4]=6;regs[0x4208/4]=0x54001870;
        regs[0x43f0/4]=0xbf000200;regs[0x43f4/4]=4;
        regs[0x43f8/4]=regs[0x43fc/4]=1;
        regs[0x4410/4]=0xbf000100;regs[0x4414/4]=4;
        regs[0x4418/4]=2;regs[0x441c/4]=3;
        for(unsigned s=0;s<4;s++){
            memory[64+4*s]=0xbf005000+4096*s;
            memory[65+4*s]=3840u<<16;
            memory[129+4*s]=1u<<31;
        }
        switch(trial){
        case 1:regs[0x7000/4]=1;break;
        case 2:regs[0xc1140/4]=2;break;
        case 3:regs[0x4208/4]|=10;break;
        case 4:regs[0x4418/4]=4;break;
        case 5:regs[0x43f4/4]=32;break;
        case 6:regs[0x453c/4]=1;break;
        case 7:regs[0x4304/4]=4;break;
        case 8:memory[64]=0x1234;break;
        case 9:memory[129]=0;break;
        case 10:regs[0x43fc/4]=2;break;
        case 11:drop=0x4300;break;
        case 12:drop=0x4404;break;
        case 13:drop=0x4208;break;
        }
        bool ok=mtk_wifi_adopt_mt6789((uintptr_t)regs,(uintptr_t)memory,mac);
        assert(ok==(trial==0) && ok==wf_net_made);
        if(trial>0 && trial<=10)assert(!writes);
        if(!ok)assert(!(regs[0x4208/4]&5) && !wf_csr && !wf_dma);
        else{
            assert(wf_tx_cidx[WF_TX_CMD]==1 && wf_rx_cidx[WF_RX_EVENT]==2 && wf_seq==15);
            assert(wf_buf_offset(true,1,3)==0xc000 && wf_buf_offset(false,1,3)==0x8000);
            assert(regs[0x4300/4]==0xbf004000 && regs[0x4400/4]==0xbf004600);
            for(unsigned s=0;s<32;s++){
                assert(memory[0x4600/4+s*4]==0xbf070000+s*4096);
                assert(memory[0x4000/4+s*4+1]==(1u<<31));
            }
        }
    }
    puts("PASS 14 handoff cases");
}
'''
with tempfile.TemporaryDirectory() as d:
    exe=Path(d)/'adopt'
    subprocess.run(['gcc','-x','c','-std=c11','-Werror','-Wall','-Wextra','-fsanitize=address,undefined',
                    '-no-pie','-o',str(exe),'-'],input=code.encode(),check=True)
    subprocess.run([str(exe)],check=True)
