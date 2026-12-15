/* MT6789 gen4m CMD_SCAN_REQ_V2 and EVENT_SCAN_DONE.
 * Vendor definitions at d9ebd801, include/nic/wsys_cmd_handler_fw.h.
 * Four out-of-band BSS entries, two 32-entry channel arrays, 4-byte
 * aligned PARAM_SSID. Only the firmware scan state is returned here. */
#ifndef HAKIOS_MTK_WIFI_SCAN_H
#define HAKIOS_MTK_WIFI_SCAN_H
#include <stdint.h>
#include <stdbool.h>
#define WF_SCAN_V2_BYTES 1188u
#define WF_SCAN_MAX_CHANNELS 64u
struct wf_scan_report {
    uint32_t beacons;
    uint8_t channels, version;
};

static inline bool wf_scan_passive(uint8_t *body, unsigned room, uint8_t seq)
{
    if (!body || room < WF_SCAN_V2_BYTES || !seq) return false;
    for (unsigned i = 0; i < WF_SCAN_V2_BYTES; ++i) body[i] = 0;
    body[0] = seq;
    /* BSS 0, passive scan, wildcard, no probe requests, full channel list. */
    body[3] = 1;
    body[6] = 2;
    body[7] = 1;
    return true;
}

static inline bool wf_scan_done(const uint8_t *body, unsigned bytes,
                               uint8_t seq, struct wf_scan_report *out)
{
    if (!body || !out || bytes < 12 || !seq || body[0] != seq ||
        !body[4] || body[4] > WF_SCAN_MAX_CHANNELS) return false;
    out->channels = body[4];
    out->version = body[6];
    out->beacons = (uint32_t)body[8] | ((uint32_t)body[9] << 8) |
        ((uint32_t)body[10] << 16) | ((uint32_t)body[11] << 24);
    return true;
}
#endif
