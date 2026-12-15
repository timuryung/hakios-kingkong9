/* CONNAC RX metadata. MT6768 uses 16 bytes, MT6789 soc2_1x1 uses 20.
 * Callers supply the actual bytes copied out of the DMA slot. */
#ifndef HAKIOS_MTK_WIFI_RX_H
#define HAKIOS_MTK_WIFI_RX_H
#include <stdint.h>
#include <stdbool.h>

struct wf_rx_layout {
    uint32_t count, payload, vector;
};

static inline uint16_t
wf_rx_u16(const uint8_t *p)
{
    return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

static inline bool
wf_rx_frame_layout(const uint8_t *f, uint32_t got, uint32_t rxd, struct wf_rx_layout *layout)
{
    if (!f || !layout || (rxd != 16 && rxd != 20) || got < rxd) return false;
    uint32_t count = wf_rx_u16(f), type = wf_rx_u16(f + 2);
    if (count > got || ((type >> 13) != 2 && (type & 0xe00f) != 0xe001)) return false;
    /* The DMA delivers status groups 4, 1, 2 and 3 in that order. */
    uint32_t groups = (type >> 9) & 15;
    uint32_t at = rxd + ((groups & 8) ? 16 : 0) + ((groups & 1) ? 16 : 0) +
        ((groups & 2) ? 8 : 0);
    uint32_t vector = (groups & 4) ? at : 0;
    if (vector) at += 24;
    if (f[6] & 0x40) at += 2;
    if (count < at + 14) return false;
    layout->count = count;
    layout->payload = at;
    layout->vector = vector;
    return true;
}

/* An event has two independent lengths. Neither may extend beyond its
 * parent. Exclude DMA padding from the body returned to the caller. */
static inline bool
wf_rx_event_length(const uint8_t *f, uint32_t got, uint32_t rxd, uint32_t header, uint32_t *length)
{
    if (!f || !length || (rxd != 16 && rxd != 20) ||
        (header != 8 && header != 12) || got < rxd + header) return false;
    uint32_t count = wf_rx_u16(f), event = wf_rx_u16(f + rxd);
    if (count > got || count < rxd + header || event < header ||
        event > count - rxd || (wf_rx_u16(f + 2) & 0xe00f) != 0xe000 ||
        wf_rx_u16(f + rxd + 2) != 0xe000) return false;
    *length = event - header;
    return true;
}
#endif
