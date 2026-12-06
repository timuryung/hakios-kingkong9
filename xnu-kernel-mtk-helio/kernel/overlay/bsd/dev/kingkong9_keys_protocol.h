/* MT6789 SWINF2 read-only PMIC transaction, shared with the host model tests.
 * Offsets/encoding: MediaTek mtk-pmic-wrap.c mt6789_regs, PWRAP_CAP_ARB.
 * Only TOPSTATUS is addressed. No PMIC write command, reset or IRQ configuration.
 */
#ifndef KINGKONG9_KEYS_PROTOCOL_H
#define KINGKONG9_KEYS_PROTOCOL_H
#include <stdint.h>
#include <stdbool.h>
#define KK9_PWR_CMD 0x880u
#define KK9_PWR_DATA 0x894u
#define KK9_PWR_CLEAR 0x8a4u
#define KK9_PWR_STATUS 0x8a8u
struct kk9_key_io {
    uint32_t (*read)(unsigned);
    void (*write)(unsigned,uint32_t);
    uint64_t (*ticks)(void);
    uint64_t timeout;
    bool pending;
};
enum { KK9_KEY_OK, KK9_KEY_NOT_INITIALIZED, KK9_KEY_BUSY,
       KK9_KEY_TIMEOUT, KK9_KEY_INVALID };
static unsigned kk9_fsm(uint32_t status) { return (status>>1)&7; }
static bool kk9_wait(struct kk9_key_io *io,unsigned wanted)
{
    uint64_t start=io->ticks();
    for (unsigned tries=0;tries<100000;tries++) {
        if (kk9_fsm(io->read(KK9_PWR_STATUS))==wanted) return true;
        if (io->ticks()-start>=io->timeout) break;
    }
    return false;
}
static bool kk9_drain(struct kk9_key_io *io)
{
    if (!io->pending) return true;
    if (kk9_fsm(io->read(KK9_PWR_STATUS))==0) { io->pending=false; return true; }
    if (!kk9_wait(io,6)) return false;
    io->write(KK9_PWR_CLEAR,1);
    if (!kk9_wait(io,0)) return false;
    io->pending=false;return true;
}
static unsigned kk9_read_topstatus(struct kk9_key_io *io,uint32_t *value)
{
    uint32_t status=io->read(KK9_PWR_STATUS);
    if (!(status&(1u<<15))) return KK9_KEY_NOT_INITIALIZED;
    if (io->pending || kk9_fsm(status)!=0) return KK9_KEY_BUSY;
    io->pending=true;
    io->write(KK9_PWR_CMD,0x28); /* read encoding: address only, bit 29 clear */
    if (!kk9_wait(io,6)) return KK9_KEY_TIMEOUT;
    uint32_t top=io->read(KK9_PWR_DATA)&0xffff;
    io->write(KK9_PWR_CLEAR,1);
    if (!kk9_wait(io,0)) return KK9_KEY_TIMEOUT;
    io->pending=false;
    if (top==0xffff) return KK9_KEY_INVALID;
    *value=top;return KK9_KEY_OK;
}
/* DT: keypad key 0=volume up; MT6366 TOPSTATUS bit 3=volume down, bit 1=power. */
static unsigned kk9_pressed(uint32_t keypad,uint32_t top)
{
    return (!(keypad&1u)?1u:0u)|(!(top&8u)?2u:0u)|(!(top&2u)?4u:0u);
}
struct kk9_debounce { unsigned previous,stable;bool primed; };
static unsigned kk9_debounce_step(struct kk9_debounce *d,unsigned sample)
{
    if (!d->primed) {
        /* Do not turn a key held during boot into an iOS long press. */
        if (sample==0) { d->primed=true;d->previous=d->stable=0; }
        return 0;
    }
    unsigned changes=(sample^d->stable)&~(sample^d->previous)&7u;
    d->stable^=changes;d->previous=sample;return changes;
}
#endif
