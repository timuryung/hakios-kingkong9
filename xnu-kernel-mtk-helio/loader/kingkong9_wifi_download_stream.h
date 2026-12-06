/* Unintegrated transfer continuation after the two successful ROM queries.
 * TX3/RX1, four slots, same fixed buffers as kingkong9_wifi_wlan_rom.h.
 * No setup, ownership, power or cleanup here: caller owns that whole lifetime.
 * Any failure latches and requires enclosing DMA shutdown before RAM restore.
 */
#ifndef KINGKONG9_WIFI_DOWNLOAD_STREAM_H
#define KINGKONG9_WIFI_DOWNLOAD_STREAM_H
#include "kingkong9_wifi_wlan_rom.h"
struct kwds_stream {unsigned tx,rx,sent,received,error;bool failed;};
static inline void kwds_after_rom(struct kwds_stream *s)
{s->tx=2;s->rx=2;s->sent=0;s->received=0;s->error=0;s->failed=false;}
static inline bool kwds_fail(struct kwds_stream *s,unsigned error)
{s->failed=true;s->error=error;return false;}
static inline bool kwds_send(struct kws_io *io,struct kwds_stream *s,const uint8_t *packet,unsigned bytes)
{
    if(s->failed)return false;
    if(!packet || bytes<64 || bytes>2112 || s->tx>=4)return kwds_fail(s,1);
    uint64_t descriptor=KWROM_RAM+s->tx*16,buffer=KWROM_RAM+0x1000+s->tx*0x1000;
    if(!(io->read(descriptor+4)&(1u<<31)))return kwds_fail(s,2);
    for(unsigned off=0;off<bytes;off+=4) {
        uint32_t word=0;
        for(unsigned j=0;j<4 && off+j<bytes;j++)word|=(uint32_t)packet[off+j]<<(8*j);
        io->write(buffer+off,word);
    }
    io->write(descriptor,(uint32_t)buffer);io->write(descriptor+8,0);io->write(descriptor+12,0);
    io->write(descriptor+4,(bytes<<16)|(1u<<30));
    unsigned next=(s->tx+1)&3;kwrom_wr(io,0x4338,next);s->sent++;
    if(!kwrom_wait(io,0x433c,0xffff,next,100000))return kwds_fail(s,3);
    if(!(io->read(descriptor+4)&(1u<<31)))return kwds_fail(s,4);
    s->tx=next;return true;
}
static inline bool kwds_receive(struct kws_io *io,struct kwds_stream *s,uint8_t *out,unsigned capacity,unsigned *bytes)
{
    if(s->failed)return false;
    if(!out || !bytes || capacity<32 || capacity>3840 || s->rx>=4)return kwds_fail(s,5);
    uint64_t descriptor=KWROM_RAM+0x100+s->rx*16,buffer=KWROM_RAM+0x5000+s->rx*0x1000;
    uint64_t start=io->ticks();uint32_t flags=0;
    for(unsigned n=0;n<10000;n++) {
        flags=io->read(descriptor+4);if(flags&(1u<<31))break;
        if(io->ticks()-start>=io->ticks_per_ms*1000)break;
        kws_delay(io,100);
    }
    if(!(flags&(1u<<31)))return kwds_fail(s,6);
    unsigned length=(flags>>16)&0x3fff;
    if(length<32 || length>capacity)return kwds_fail(s,7);
    for(unsigned off=0;off<length;off+=4) {
        uint32_t word=io->read(buffer+off);
        for(unsigned j=0;j<4 && off+j<length;j++)out[off+j]=(uint8_t)(word>>(8*j));
    }
    *bytes=length;
    io->write(descriptor+4,3840u<<16);kwrom_wr(io,0x4418,s->rx);
    s->rx=(s->rx+1)&3;s->received++;return true;
}
#endif
