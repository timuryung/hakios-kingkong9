"""Compile the kernel DT entry point with instrumented platform functions."""
from pathlib import Path
import tempfile,subprocess
src=(Path(__file__).resolve().parents[2]/'xnu-kernel-mtk-helio/kernel/overlay/bsd/dev/mtk_connsys.c').read_text()
snippet=src[src.index('static void\nkk9_wlan_thread'):src.index('void\nmtk_connsys_init')]
program=r"""
#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define __unused __attribute__((unused))
#define kSuccess 0
#define KERN_SUCCESS 0
#define hakios_host_keep_add(...) ((void)0)
typedef unsigned thread_t,wait_result_t,DTEntry;
typedef uintptr_t vm_offset_t;
static uint32_t connsys_step,mode,ns,starts,maps,attempts,releases;
static uint8_t mac[]={2,1,2,3,4,5};
static uint32_t mailbox[16]={0x57394b4b,0x314e414c,0x18000000,0,0x100000,0,
        0xbf000000,0,0x600000,0,0x7e000000,0,0x500000,0,15,0};
static bool PE_parse_boot_argn(const char *k,void *p,unsigned len) {
    assert(len==4);
    if(!strcmp(k,"cpus")) {*(unsigned *)p=mode==4?2:1;return true;}
    assert(!strcmp(k,"kk9_wlan"));
    *(unsigned *)p=mode==2?13:mode==3?17:ns;
    return mode!=1;
}
static int SecureDTLookupEntry(void *a,const char *k,DTEntry *p){
    assert(!a&&!strcmp(k,"/chosen"));*p=7;return mode==5;
}
static int SecureDTGetProperty(DTEntry node,const char *name,void **p,unsigned *size){
    assert(node==7);
    if(!strcmp(name,"darwin-board")){
        *size=mode==6?9:10;*p=mode==7?"kingkong8":"kingkong9";
    }else if(!strcmp(name,"kingkong9-wlan")){
        *size=mode==8?60:64;*p=mailbox;return mode==9;
    }else{
        assert(!strcmp(name,"mac-address-wifi0"));
        *size=mode==10?4:6;*p=mac;return mode==11;
    }
    return 0;
}
static vm_offset_t ml_io_map_unmappable(uint64_t p,uint64_t n,unsigned f) {
    if(maps++==0){assert(p==0x18000000&&n==0x100000&&f==7);return mode==14?0:1;}
    assert(maps==2&&p==0xbf000000&&n==0x600000&&f==6);return mode==15?0:2;
}
static void ml_io_unmap(vm_offset_t p,unsigned n){assert(p==1&&n==0x100000);releases++;}
static bool mtk_wifi_adopt_mt6789(vm_offset_t csr,vm_offset_t dma,const uint8_t *address) {
    assert(csr==1&&dma==2&&address==mac);attempts++;return mode!=16;
}
static void mtk_wifi_start(unsigned s){assert(s==ns);starts++;}
static unsigned current_thread(void){return 7;}
static void thread_terminate(unsigned t){assert(t==7);}
static void thread_deallocate(unsigned t){assert(t==7);}
static int kernel_thread_start_priority(void (*fn)(void *,unsigned),void *p,int pri,unsigned *t){
    assert(!p&&pri==80);
    if(mode==17)return -1;
    *t=7;fn(p,0);return 0;
}
"""+snippet+r"""
int main(void){
    for(ns=14;ns<=16;ns++)for(mode=0;mode<34;mode++){
        connsys_step=starts=maps=attempts=releases=0;
        memset(mac,0,6);mac[0]=mode==12?1:mode==13?0:2;
        if(mode>=18)mailbox[mode-18]^=1;
        assert(kk9_wlan_init()==(mode!=1));
        if(mode>=18)mailbox[mode-18]^=1;
        assert(starts==(mode==0));
        assert(releases==(mode==15));
        assert(attempts==(mode==0||mode==16||mode==17));
        assert(maps==(mode==14?1:mode==0||(mode>=15&&mode<=17)?2:0));
    }
    puts("PASS 102 dispatch cases including every manifest word, board, address, mapping, worker and CPU guards");
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe=Path(tmp)/'dispatch'
    subprocess.run(['gcc','-x','c','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                    '-no-pie','-o',str(exe),'-'],input=program.encode(),check=True)
    subprocess.run([str(exe)],check=True)
