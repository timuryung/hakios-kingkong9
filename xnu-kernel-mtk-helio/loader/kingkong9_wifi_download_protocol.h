/* Pure soc2_2/MT6631 firmware-download packet codec. No hardware access.
 * The caller must separately validate the exact firmware, DMA bounds and
 * enclosing reset/power/RAM rollback. Not yet integrated in a boot image.
 */
#ifndef KINGKONG9_WIFI_DOWNLOAD_PROTOCOL_H
#define KINGKONG9_WIFI_DOWNLOAD_PROTOCOL_H
#include "kingkong9_wifi_wlan_protocol.h"
#define KWDL_CHUNK_MAX 2048u
static inline void kwdl_put32(uint8_t *p,uint32_t v)
{for(unsigned i=0;i<4;i++)p[i]=(uint8_t)(v>>(8*i));}
static inline unsigned kwdl_header(uint8_t *out,unsigned capacity,unsigned payload,uint8_t command,uint8_t sequence)
{
    if(!out || payload>KWDL_CHUNK_MAX || capacity<64+payload) return 0;
    volatile uint8_t *p=out;for(unsigned i=0;i<64+payload;i++)p[i]=0;
    unsigned total=64+payload,inner=total-32;
    p[0]=(uint8_t)total;p[1]=(uint8_t)(total>>8);
    p[3]=command?0x80:0xf8;p[5]=0xa0;p[7]=command?2:3;
    p[32]=(uint8_t)inner;p[33]=(uint8_t)(inner>>8);
    p[36]=command;p[37]=0xa0;p[39]=sequence;
    return total;
}
static inline unsigned kwdl_config(uint8_t *out,unsigned capacity,uint8_t sequence,unsigned region)
{
    /* Exact phone-verified N9 encrypted regions; mode: ACK, AES/key3/reset.
     * Feature bit5 chooses the eventual entry; it is not a download-mode bit.
     */
    const uint32_t address[]={0x77000,0x02013400,0x40100000};
    const uint32_t length[]={3728,272,9824};
    if(region>=3)return 0;
    unsigned n=kwdl_header(out,capacity,12,1,sequence);if(!n)return 0;
    kwdl_put32(out+64,address[region]);kwdl_put32(out+68,length[region]);
    kwdl_put32(out+72,0x8000000f);return n;
}
static inline unsigned kwdl_data(uint8_t *out,unsigned capacity,uint8_t sequence,const uint8_t *data,unsigned length)
{
    if(!data || !length || length>KWDL_CHUNK_MAX)return 0;
    unsigned n=kwdl_header(out,capacity,length,0,sequence);if(!n)return 0;
    for(unsigned i=0;i<length;i++)out[64+i]=data[i];return n;
}
static inline unsigned kwdl_pending(uint8_t *out,unsigned capacity,uint8_t sequence)
{return kwdl_header(out,capacity,0,4,sequence);}
static inline unsigned kwdl_start(uint8_t *out,unsigned capacity,uint8_t sequence)
{
    unsigned n=kwdl_header(out,capacity,8,2,sequence);if(!n)return 0;
    kwdl_put32(out+64,1);kwdl_put32(out+68,0x77000);return n;
}
static inline bool kwdl_status(const uint8_t *frame,unsigned bytes,uint8_t sequence,uint8_t event,uint8_t *status)
{
    if(!frame || !status || bytes<32 || bytes>128 || (event!=1 && event!=3))return false;
    unsigned rx=kwr_le16(frame),length=kwr_le16(frame+20);
    if(rx<32 || rx>bytes || length<12 || length>rx-20 ||
        (kwr_le16(frame+2)&0xe00f)!=0xe000 || kwr_le16(frame+22)!=0xe000 ||
        frame[24]!=event || frame[25]!=sequence)return false;
    *status=frame[28];return true;
}
#endif
