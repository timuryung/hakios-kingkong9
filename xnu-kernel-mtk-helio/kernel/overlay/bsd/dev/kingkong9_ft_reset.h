/* GPIO152 is the FT8725 reset line in the captured DT and stock driver.
 * Only its output latch changes. Reject any mux/direction change; retain the
 * exact original level so an interrupted probe can restore it before return. */
#ifndef KINGKONG9_FT_RESET_H
#define KINGKONG9_FT_RESET_H
#include <stdint.h>
#include <stdbool.h>
#define KK9_FT_RESET_MASK (1u<<24)
struct kk9_ft_reset {
    uint32_t (*read)(unsigned,unsigned);
    void (*write)(unsigned,unsigned,uint32_t);
    uint32_t original;
    bool owned,changed;
};
static bool kk9_ft_reset_restore(struct kk9_ft_reset *s)
{
    if (!s->owned) return true;
    if ((s->read(0,0x430)&7) || !(s->read(0,0x40)&KK9_FT_RESET_MASK)) return false;
    if (s->changed) s->write(0,s->original?0x144:0x148,KK9_FT_RESET_MASK);
    bool restored=(s->read(0,0x140)&KK9_FT_RESET_MASK)==s->original;
    s->owned=!restored;return restored;
}
static bool kk9_ft_reset_release(struct kk9_ft_reset *s)
{
    if (s->owned || (s->read(0,0x430)&7) || !(s->read(0,0x40)&KK9_FT_RESET_MASK)) return false;
    s->original=s->read(0,0x140)&KK9_FT_RESET_MASK;
    s->changed=!s->original;s->owned=true;
    if (s->changed) s->write(0,0x144,KK9_FT_RESET_MASK);
    return (s->read(0,0x140)&KK9_FT_RESET_MASK)!=0;
}
#endif
