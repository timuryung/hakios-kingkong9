#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/kernel/overlay/bsd/dev/mtk_wifi_rx.h"

int main(void) {
    uint8_t p[256]={0};
    uint32_t length=0;
    /* Both captured 36-byte ROM replies use an 8-byte event header. */
    for (int i=1;i<=2;i++) {
        assert(fread(p,1,36,stdin)==36);
        assert(wf_rx_event_length(p,36,20,8,&length) && length==8 && p[25]==i);
        assert(!wf_rx_event_length(p,36,16,8,&length));
        for (unsigned n=0;n<36;n++) assert(!wf_rx_event_length(p,n,20,8,&length));
    }
    puts("PASS native ROM replies and truncations");
    p[20]=13;
    assert(wf_rx_event_length(p,36,20,12,&length) && length==1);
    p[20]=17;
    assert(!wf_rx_event_length(p,36,20,12,&length));
    p[20]=11;
    assert(!wf_rx_event_length(p,36,20,12,&length));
    puts("PASS nested length checks and DMA padding");
    for (unsigned base=16;base<=20;base+=4)
    for (unsigned groups=0;groups<16;groups++)
    for (unsigned pad=0;pad<=2;pad+=2) {
        memset(p,0,sizeof p);
        const unsigned group_sizes[]={16,8,24,16};
        unsigned at=base+pad;
        for(unsigned i=0;i<4;i++)if(groups&(1u<<i))at+=group_sizes[i];
        p[3]=0x40|(groups<<1);p[6]=pad?64:0;
        p[0]=at+24;
        struct wf_rx_layout r;
        assert(wf_rx_frame_layout(p,at+24,base,&r));
        assert(r.payload==at && r.count==at+24 && r.vector==((groups&4)?at-pad-24:0));
        assert(!wf_rx_frame_layout(p,at+23,base,&r));
        p[0]=at+13;
        assert(!wf_rx_frame_layout(p,sizeof p,base,&r));
    }
    puts("PASS 64 status group and alignment combinations");
}
