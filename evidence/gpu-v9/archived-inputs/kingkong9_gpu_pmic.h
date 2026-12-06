/* MT6789 SWINF2 + MT6366 GPU rails. Read-only bring-up transaction layer.
 * References: captured MT6366/mt6358-regulator DT, vendor mtk-pmic-wrap.c,
 * mt6358-regulator.c and mt6358/registers.h (gpu-bringup/reference-*).
 * No PMIC reset, voltage write, interrupt acknowledgement or foreign FIFO drain.
 */
#ifndef KINGKONG9_GPU_PMIC_H
#define KINGKONG9_GPU_PMIC_H
#include <stdint.h>
#include <stdbool.h>
#define KG_PWR 0x10026000ULL
#define KG_CMD 0x880u
#define KG_DATA 0x894u
#define KG_CLEAR 0x8a4u
#define KG_STATUS 0x8a8u
struct kg_io {
    uint32_t (*read)(uint64_t);
    void (*write)(uint64_t,uint32_t);
    uint64_t (*ticks)(void);
    void (*delay_us)(unsigned);
    uint64_t timeout;
    bool pending;
};
enum { KG_OK, KG_UNINITIALIZED, KG_BUSY, KG_TIMEOUT, KG_BAD_REGISTER, KG_INVALID };
static inline unsigned kg_fsm(uint32_t status) { return (status>>1)&7; }
static inline bool kg_wait_pmic(struct kg_io *io,unsigned wanted)
{
    uint64_t start=io->ticks();
    for (unsigned i=0;i<100000;i++) {
        if (kg_fsm(io->read(KG_PWR+KG_STATUS))==wanted) return true;
        if (io->ticks()-start>=io->timeout) break;
    }
    return false;
}
static inline bool kg_pmic_readable(unsigned reg)
{
    switch (reg) {
    case 0xa: case 0x1508: case 0x151e: case 0x1520: case 0x1526:
    case 0x1bc8: case 0x1be2: case 0x1be4: case 0x1bf4: return true;
    default:return false;
    }
}
static inline bool kg_pmic_drain(struct kg_io *io)
{
    if (!io->pending) return true;
    if (kg_fsm(io->read(KG_PWR+KG_STATUS))==0) {io->pending=false;return true;}
    if (!kg_wait_pmic(io,6)) return false;
    io->write(KG_PWR+KG_CLEAR,1);
    if (!kg_wait_pmic(io,0)) return false;
    io->pending=false;return true;
}
static inline unsigned kg_pmic_read(struct kg_io *io,unsigned reg,uint32_t *out)
{
    if (!kg_pmic_readable(reg)) return KG_BAD_REGISTER;
    uint32_t status=io->read(KG_PWR+KG_STATUS);
    if (!(status&(1u<<15))) return KG_UNINITIALIZED;
    if (io->pending || kg_fsm(status)!=0) return KG_BUSY;
    io->pending=true;
    io->write(KG_PWR+KG_CMD,reg); /* bit 29 CLEAR: read command, never a PMIC write */
    if (!kg_wait_pmic(io,6)) return KG_TIMEOUT;
    uint32_t value=io->read(KG_PWR+KG_DATA)&0xffff;
    io->write(KG_PWR+KG_CLEAR,1);
    if (!kg_wait_pmic(io,0)) return KG_TIMEOUT;
    io->pending=false;
    if (value==0xffff) return KG_INVALID;
    *out=value;return KG_OK;
}
#endif
