/* MT6789 pin adapter: GPIO130/131 only; GPIO152 reset is read, never written.
 * Bank 0 is GPIO, bank 1 is captured IOCFG_LM. The caller owns the pins and
 * masks IRQs on the single enabled CPU through acquisition and restoration.
 * GPIO mode uses MediaTek MWR; DIR/DOUT/EH use atomic SET/CLR aliases. */
#ifndef KINGKONG9_FT_GPIO_H
#define KINGKONG9_FT_GPIO_H
#include <stdint.h>
#include <stdbool.h>
#define KK9_FT_PIN_MASK 0xcu
#define KK9_FT_MODE_MASK 0x7700u
#define KK9_FT_EH_MASK 0x8001u
struct kk9_ft_pins {
    uint32_t (*read)(unsigned bank,unsigned offset);
    void (*write)(unsigned bank,unsigned offset,uint32_t value);
    uint32_t mode,dir,dout,eh,resetmode,din,rejected;
    bool owned;
};
static void kk9_ft_pin_bits(struct kk9_ft_pins *p,unsigned bank,unsigned offset,uint32_t mask,uint32_t value)
{
    if (mask&~value) p->write(bank,offset+8,mask&~value);
    if (mask&value) p->write(bank,offset+4,mask&value);
}
static bool kk9_ft_pins_restore(struct kk9_ft_pins *p)
{
    if (!p->owned) return true;
    p->write(0,0x48,KK9_FT_PIN_MASK); /* release both open-drain lines */
    kk9_ft_pin_bits(p,0,0x140,KK9_FT_PIN_MASK,p->dout);
    kk9_ft_pin_bits(p,1,0x80,KK9_FT_EH_MASK,p->eh);
    p->write(0,0x40c,0x8800|(p->mode&KK9_FT_MODE_MASK));
    kk9_ft_pin_bits(p,0,0x40,KK9_FT_PIN_MASK,p->dir);
    bool same=p->read(0,0x400)==p->mode && p->read(0,0x40)==p->dir &&
        p->read(0,0x140)==p->dout && p->read(1,0x80)==p->eh;
    p->owned=!same; /* retain ownership if restoration needs another attempt */
    return same;
}
static bool kk9_ft_pins_acquire(struct kk9_ft_pins *p)
{
    if (p->owned) return false;
    p->mode=p->read(0,0x400);p->dir=p->read(0,0x40);
    p->dout=p->read(0,0x140);p->eh=p->read(1,0x80);
    p->resetmode=p->read(0,0x430);p->din=p->read(0,0x240);
    /* Decline unexpected boot state instead of resetting or powering the IC. */
    p->rejected=(((p->mode&KK9_FT_MODE_MASK)!=0x1100)?1u:0u)|
        ((p->dir&KK9_FT_PIN_MASK)?2u:0u)|((p->resetmode&7)?4u:0u)|
        (!(p->dir&(1u<<24))?8u:0u)|(!(p->dout&(1u<<24))?16u:0u)|
        ((p->din&KK9_FT_PIN_MASK)!=KK9_FT_PIN_MASK?64u:0u);
    /* Reset is a verified GPIO output. Its input buffer need not be enabled;
     * the latch is authoritative, while an ID response proves IC readiness. */
    if (p->rejected) return false;
    p->owned=true;
    p->write(0,0x148,KK9_FT_PIN_MASK); /* low latch, pins are still inputs */
    p->write(1,0x88,KK9_FT_EH_MASK); /* normal GPIO driving, retain strength */
    p->write(0,0x40c,0x8800); /* both pin functions -> GPIO */
    bool ready=(p->read(0,0x400)&KK9_FT_MODE_MASK)==0 &&
        (p->read(0,0x140)&KK9_FT_PIN_MASK)==0 && (p->read(1,0x80)&KK9_FT_EH_MASK)==0;
    if (!ready) {p->rejected=128;kk9_ft_pins_restore(p);return false;}
    return true;
}
static void kk9_ft_pin_low(struct kk9_ft_pins *p,unsigned pin,bool low)
{
    if (!p->owned || pin>1) return;
    p->write(0,low?0x44:0x48,1u<<(pin+2));
}
static bool kk9_ft_pin_high(struct kk9_ft_pins *p,unsigned pin)
{
    return p->owned && pin<=1 && (p->read(0,0x240)&(1u<<(pin+2)))!=0;
}
#endif
