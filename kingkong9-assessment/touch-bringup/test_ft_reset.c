#include <assert.h>
#include <stdio.h>
#include "kingkong9_ft_reset.h"
static uint32_t mode,dir,dout;static unsigned writes;static bool ignore_set,ignore_clear;
static uint32_t read_reg(unsigned bank,unsigned off) {
    assert(bank==0);
    if (off==0x430) return mode;
    if (off==0x40) return dir;
    assert(off==0x140);return dout;
}
static void write_reg(unsigned bank,unsigned off,uint32_t v) {
    assert(bank==0 && v==KK9_FT_RESET_MASK && (off==0x144 || off==0x148));
    writes++;
    if (off==0x144 && !ignore_set) dout|=v;
    if (off==0x148 && !ignore_clear) dout&=~v;
}
static struct kk9_ft_reset state;
static void reset(void) {
    mode=0x22000000;dir=0x3fc00000;dout=0x10c00000;writes=0;
    ignore_set=ignore_clear=false;
    state=(struct kk9_ft_reset){.read=read_reg,.write=write_reg};
}
int main(void) {
    reset();assert(kk9_ft_reset_release(&state) && state.changed && state.owned && writes==1);
    assert(dout==0x11c00000 && mode==0x22000000 && dir==0x3fc00000);
    /* Return or panic while waiting for the IC must undo the release. */
    assert(kk9_ft_reset_restore(&state) && !state.owned && dout==0x10c00000 && writes==2);
    assert(kk9_ft_reset_restore(&state) && writes==2);
    reset();dout|=KK9_FT_RESET_MASK;assert(kk9_ft_reset_release(&state) && !state.changed && writes==0);
    assert(kk9_ft_reset_restore(&state) && dout==0x11c00000 && writes==0);
    reset();mode|=1;assert(!kk9_ft_reset_release(&state) && writes==0 && !state.owned);
    reset();dir&=~KK9_FT_RESET_MASK;assert(!kk9_ft_reset_release(&state) && writes==0 && !state.owned);
    reset();ignore_set=true;assert(!kk9_ft_reset_release(&state) && state.owned);
    assert(kk9_ft_reset_restore(&state) && !state.owned && dout==0x10c00000);
    reset();assert(kk9_ft_reset_release(&state));ignore_clear=true;
    assert(!kk9_ft_reset_restore(&state) && state.owned);
    ignore_clear=false;assert(kk9_ft_reset_restore(&state) && !state.owned);
    reset();assert(kk9_ft_reset_release(&state));mode|=1;
    assert(!kk9_ft_reset_restore(&state) && writes==1);mode&=~1u;
    assert(kk9_ft_reset_restore(&state) && !state.owned);
    puts("PASS: reset latch only, original high/low preservation, interruption recovery, unexpected mux/direction refusal and readback failures");
}
