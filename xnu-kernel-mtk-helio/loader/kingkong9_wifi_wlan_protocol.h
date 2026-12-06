/* MT6789 soc2_1x1 ROM register query codec. No MMIO or DMA operations here.
 * Layout: vendor wsys_cmd_handler_fw.h / nic_init_cmd_event.h and
 * soc2_1x1.init_evt_rxd_size=20. This is NOT the old port's 16-byte RXD.
 * Only TOP_HVR/TOP_FVR reads are supported by this bring-up interface.
 */
#ifndef KINGKONG9_WIFI_WLAN_PROTOCOL_H
#define KINGKONG9_WIFI_WLAN_PROTOCOL_H
#define KWR_HVR 0x80021000u
#define KWR_FVR 0x80021004u
#define KWR_QUERY_BYTES 76u
#define KWR_RXD_BYTES 20u
static inline uint16_t kwr_le16(const uint8_t *p)
{return (uint16_t)p[0]|((uint16_t)p[1]<<8);}
static inline uint32_t kwr_le32(const uint8_t *p)
{return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}
static inline bool kwr_address(uint32_t address) {return address==KWR_HVR || address==KWR_FVR;}
static inline unsigned kwr_query(uint8_t *out,unsigned capacity,uint8_t seq,uint32_t address)
{
    if(!out || capacity<KWR_QUERY_BYTES || !kwr_address(address)) return 0;
    volatile uint8_t *dst=out;
    for(unsigned i=0;i<KWR_QUERY_BYTES;i++) dst[i]=0;
    dst[0]=KWR_QUERY_BYTES;dst[3]=0x80;dst[5]=0xa0;dst[7]=2;
    dst[32]=KWR_QUERY_BYTES-32;dst[36]=3;dst[37]=0xa0;dst[39]=seq;
    /* body: query=0, reserved[3], address, data=0 */
    for(unsigned i=0;i<4;i++) dst[68+i]=(uint8_t)(address>>(8*i));
    return KWR_QUERY_BYTES;
}
enum kwr_event_status {KWR_EVENT_OK=0,KWR_EVENT_SHORT,KWR_EVENT_LENGTH,KWR_EVENT_TYPE,
    KWR_EVENT_ID,KWR_EVENT_SEQUENCE,KWR_EVENT_ADDRESS};
static inline enum kwr_event_status kwr_reply(const uint8_t *frame,unsigned bytes,
    uint8_t seq,uint32_t address,uint32_t *value)
{
    if(!frame || !value || bytes<36) return KWR_EVENT_SHORT;
    /* Require both declared lengths to include the eight-byte register reply.
     * DMA alignment padding may follow; never parse outside the supplied bytes.
     */
    unsigned rx=kwr_le16(frame),event=kwr_le16(frame+KWR_RXD_BYTES);
    if(bytes>4096 || rx<36 || rx>bytes || event<16 || event>rx-KWR_RXD_BYTES)
        return KWR_EVENT_LENGTH;
    if((kwr_le16(frame+2)&0xe00f)!=0xe000 || kwr_le16(frame+22)!=0xe000)
        return KWR_EVENT_TYPE;
    if(frame[24]!=2) return KWR_EVENT_ID;
    if(frame[25]!=seq) return KWR_EVENT_SEQUENCE;
    if(!kwr_address(address) || kwr_le32(frame+28)!=address) return KWR_EVENT_ADDRESS;
    *value=kwr_le32(frame+32);return KWR_EVENT_OK;
}
#endif
