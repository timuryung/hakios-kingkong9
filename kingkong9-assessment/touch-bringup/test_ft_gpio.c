#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "kingkong9_ft_gpio.h"
static uint32_t mode,dir,dout,eh,resetmode,din;
static unsigned writes;static bool ignore_mode;
static uint32_t read_reg(unsigned bank,unsigned off) {
    if (bank==1) {assert(off==0x80);return eh;}
    assert(bank==0);
    switch (off) {
    case 0x400:return mode;case 0x40:return dir;case 0x140:return dout;
    case 0x430:return resetmode;case 0x240:return din&~(dir&0xc);
    default:assert(0);return 0;
    }
}
static void write_reg(unsigned bank,unsigned off,uint32_t v) {
    writes++;
    if (bank==1) {
        assert((off==0x84 || off==0x88) && !(v&~KK9_FT_EH_MASK));
        if (off==0x84) eh|=v;else eh&=~v;
    } else if (off==0x40c) {
        assert(!(v&~0xff00) && (v&0x8800)==0x8800);
        if (!ignore_mode) mode=(mode&~KK9_FT_MODE_MASK)|(v&KK9_FT_MODE_MASK);
    } else {
        assert(bank==0 && !(v&~KK9_FT_PIN_MASK));
        switch (off) {
        case 0x44:assert(!(dout&v));dir|=v;break; /* never drive high */
        case 0x48:dir&=~v;break;
        case 0x144:dout|=v;break;case 0x148:dout&=~v;break;
        default:assert(0);
        }
    }
}
static struct kk9_ft_pins pins;
static void reset(void) {
    mode=0x12341132;dir=0x13241210;dout=0x532498fc;eh=0xa5a5a5a5;
    resetmode=0x44556600;din=0x0100000c;writes=0;ignore_mode=false;
    pins=(struct kk9_ft_pins){.read=read_reg,.write=write_reg};
}
int main(void) {
    reset();uint32_t old[4]={mode,dir,dout,eh};
    assert(kk9_ft_pins_acquire(&pins) && pins.owned);
    assert(!(mode&KK9_FT_MODE_MASK) && !(dout&0xc) && !(eh&KK9_FT_EH_MASK));
    assert(kk9_ft_pin_high(&pins,0) && kk9_ft_pin_high(&pins,1));
    kk9_ft_pin_low(&pins,0,true);assert(!kk9_ft_pin_high(&pins,0) && kk9_ft_pin_high(&pins,1));
    kk9_ft_pin_low(&pins,1,true);assert(!kk9_ft_pin_high(&pins,1));
    kk9_ft_pin_low(&pins,0,false);kk9_ft_pin_low(&pins,1,false);
    assert(kk9_ft_pins_restore(&pins) && !pins.owned);
    assert(mode==old[0] && dir==old[1] && dout==old[2] && eh==old[3]);
    unsigned n=writes;assert(kk9_ft_pins_restore(&pins) && writes==n);
    reset();mode&=~0x700;assert(!kk9_ft_pins_acquire(&pins) && writes==0);
    reset();dir|=4;assert(!kk9_ft_pins_acquire(&pins) && writes==0);
    reset();resetmode|=1;assert(!kk9_ft_pins_acquire(&pins) && writes==0);
    reset();dout&=~(1u<<24);assert(!kk9_ft_pins_acquire(&pins) && writes==0);
    reset();din&=~4;assert(!kk9_ft_pins_acquire(&pins) && writes==0);
    reset();ignore_mode=true;assert(!kk9_ft_pins_acquire(&pins) && !pins.owned);
    assert(mode==old[0] && dir==old[1] && dout==old[2] && eh==old[3]);
    reset();assert(kk9_ft_pins_acquire(&pins));ignore_mode=true;
    assert(!kk9_ft_pins_restore(&pins) && pins.owned);
    ignore_mode=false;assert(kk9_ft_pins_restore(&pins) && !pins.owned);
    puts("PASS: pin write allowlist, open drain, complete restoration, unexpected-state refusal, readback failure and restore retry");
}
