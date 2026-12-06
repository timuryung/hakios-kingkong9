/* MT6789 / MT6366 connectivity baseline. Read-only PMIC transactions and
 * always-on power/protection registers; never access the powered-off radio.
 * SWINF2 protocol is the tested kingkong9_gpu_pmic.h protocol with a separate
 * connectivity-register allowlist. Reference register definitions/provenance:
 * kingkong9-assessment/wifi-bringup/reference-mt6789 and gpu-bringup/reference-mt6789.
 */
#ifndef KINGKONG9_WIFI_STATE_H
#define KINGKONG9_WIFI_STATE_H
#include <stdint.h>
#include <stdbool.h>
#define KW_PWR 0x10026000ULL
#define KW_CMD 0x880u
#define KW_DATA 0x894u
#define KW_CLEAR 0x8a4u
#define KW_STATUS 0x8a8u
struct kw_io {
    uint32_t (*read)(uint64_t);
    void (*write)(uint64_t,uint32_t);
    uint64_t (*ticks)(void);
    uint64_t timeout;
    bool pending;
};
enum { KW_OK, KW_UNINITIALIZED, KW_BUSY, KW_TIMEOUT, KW_BAD_REGISTER, KW_INVALID };
static inline unsigned kw_fsm(uint32_t status) { return (status>>1)&7; }
static inline bool kw_wait(struct kw_io *io,unsigned wanted)
{
    uint64_t start=io->ticks();
    for (unsigned i=0;i<100000;i++) {
        if (kw_fsm(io->read(KW_PWR+KW_STATUS))==wanted) return true;
        if (io->ticks()-start>=io->timeout) break;
    }
    return false;
}
static inline bool kw_readable(unsigned reg)
{
    switch (reg) {
    case 0xa: case 0x1c58: case 0x1c66: case 0x1d1c: case 0x1d2a:
    case 0x1d2c: case 0x1d88: case 0x1d96: case 0x1e28: case 0x1e8c: return true;
    default:return false;
    }
}
static inline bool kw_drain(struct kw_io *io)
{
    if (!io->pending) return true;
    if (kw_fsm(io->read(KW_PWR+KW_STATUS))==0) {io->pending=false;return true;}
    if (!kw_wait(io,6)) return false;
    io->write(KW_PWR+KW_CLEAR,1);
    if (!kw_wait(io,0)) return false;
    io->pending=false;return true;
}
static inline unsigned kw_read(struct kw_io *io,unsigned reg,uint32_t *out)
{
    if (!kw_readable(reg)) return KW_BAD_REGISTER;
    uint32_t status=io->read(KW_PWR+KW_STATUS);
    if (!(status&(1u<<15))) return KW_UNINITIALIZED;
    if (io->pending || kw_fsm(status)!=0) return KW_BUSY;
    io->pending=true;
    io->write(KW_PWR+KW_CMD,reg); /* bit 29 clear: read, never a PMIC write */
    if (!kw_wait(io,6)) return KW_TIMEOUT;
    uint32_t value=io->read(KW_PWR+KW_DATA)&0xffff;
    io->write(KW_PWR+KW_CLEAR,1);
    if (!kw_wait(io,0)) return KW_TIMEOUT;
    io->pending=false;
    if (value==0xffff) return KW_INVALID;
    *out=value;return KW_OK;
}
#endif
