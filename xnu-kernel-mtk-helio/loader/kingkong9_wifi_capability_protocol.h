/* MT6789 running-firmware capability codec. No hardware access; not enabled.
 * Layouts: pinned gen4m asicFillCmdTxdInfo, WIFI_CMD, WIFI_EVENT and
 * EVENT_NIC_CAPABILITY_V2 in wifi-bringup/reference-mt6789.
 * Commands go through TX15, not the ROM/download TX3 transport.
 */
#ifndef KINGKONG9_WIFI_CAPABILITY_PROTOCOL_H
#define KINGKONG9_WIFI_CAPABILITY_PROTOCOL_H
#include "kingkong9_wifi_wlan_protocol.h"
#define KWCP_MAX_RX 3840u
struct kwcp_capability {
    unsigned elements, hardware_count, software_count, phy_count;
    uint16_t product, software, build;
    uint8_t eco, ht, vht, band5;
};
static inline unsigned kwcp_query(uint8_t *out, unsigned capacity, uint8_t sequence)
{
    if (!out || capacity < 64 || !sequence) return 0;
    for (unsigned i=0; i<64; i++) out[i]=0;
    out[0]=64; out[3]=0x80; out[5]=0xa0; out[7]=2;
    out[32]=32; out[36]=0x8a; out[37]=0xa0;
    out[39]=sequence; out[42]=3;
    return 64;
}
/* Preserve the caller's result on every invalid/truncated/stale event.
 * Unknown TLVs are length-checked and skipped, not interpreted as proof.
 * Require the hardware/software/PHY elements before declaring capability.
 */
static inline bool kwcp_parse(const uint8_t *frame, unsigned bytes, uint8_t sequence,
                             struct kwcp_capability *result)
{
    if (!frame || !result || !sequence || bytes<36 || bytes>KWCP_MAX_RX) return false;
    unsigned rx=kwr_le16(frame), event=kwr_le16(frame+20);
    if (rx<36 || rx>bytes || event<16 || event>rx-20 ||
        (kwr_le16(frame+2)&0xe00f)!=0xe000 || kwr_le16(frame+22)!=0xe000 ||
        frame[24]!=0xec || frame[25]!=sequence) return false;
    const uint8_t *body=frame+32;
    unsigned length=event-12, count=kwr_le16(body), at=4;
    if (!count || count>(length-4)/8) return false;
    struct kwcp_capability cap={0}; cap.elements=count;
    for (unsigned i=0; i<count; i++) {
        if (length-at<8) return false;
        uint32_t tag=kwr_le32(body+at), size=kwr_le32(body+at+4);
        at+=8;
        if (size>length-at) return false;
        const uint8_t *data=body+at;
        if (tag==5) {
            if (size<20 || cap.hardware_count++) return false;
            cap.product=kwr_le16(data); cap.eco=data[2];
        } else if (tag==6) {
            if (size<24 || cap.software_count++) return false;
            cap.software=kwr_le16(data); cap.build=kwr_le16(data+2);
        } else if (tag==8) {
            if (size<12 || cap.phy_count++) return false;
            cap.ht=data[0]; cap.vht=data[1]; cap.band5=data[2];
        }
        at+=size;
    }
    if (at!=length || cap.hardware_count!=1 || cap.software_count!=1 || cap.phy_count!=1) return false;
    /* This loader has no libc. Avoid emitting a runtime memcpy call. */
    volatile unsigned char *dst=(volatile unsigned char *)result;
    for(unsigned i=0;i<sizeof(cap);i++)dst[i]=((const unsigned char *)&cap)[i];
    return true;
}
#endif
