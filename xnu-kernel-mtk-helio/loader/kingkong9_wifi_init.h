/* MT6789/MT6631 WMT initialization; only after verified full STP mode.
 * The enclosing loader resets the MCU and restores full EMI/power state.
 */
#ifndef KINGKONG9_WIFI_INIT_H
#define KINGKONG9_WIFI_INIT_H
#include "kingkong9_wifi_wmt.h"
#include "kingkong9_wifi_init_commands.h"
struct kwmi_step {bool sent,replied;unsigned length;uint32_t header;uint16_t crc;uint8_t reply[KWS_STP_ROOM];};
struct kwmi_result {bool complete;unsigned completed,stage,error,rx_count;
    unsigned failure_length,failure_at;uint32_t failure_header;
#if defined(PROBE_WIFI_INIT_EXTENDED)
    uint8_t raw[1024];
#else
    uint8_t raw[512];
#endif
    struct kwmi_step steps[KWMI_STEP_COUNT];};
static inline void kwmi_run(struct kwmt_io *io,struct kwst_parser *stp,struct kwmi_result *r)
{
    volatile uint8_t *zero=(volatile uint8_t *)r;
    for(unsigned i=0;i<sizeof(*r);i++) zero[i]=0;
    /* One full-mode query was sent as seq0. Keep its live RX state. */
    unsigned seq=1;uint8_t frame[70];
    for(unsigned i=0;i<KWMI_STEP_COUNT;i++) {
        r->stage=i+1;const struct kwmi_command *cmd=&kwmi_commands[i];
        struct kwmi_step *s=&r->steps[i];
        if(cmd->delay_us) io->delay_us(cmd->delay_us);
        unsigned n=kwst_encode(frame,sizeof(frame),seq,stp->ack,4,cmd->tx,cmd->tx_len);
        if(!n || !io->send(frame,n)) {r->error=1;return;}
        s->sent=true;
        for(unsigned tries=0;tries<cmd->polls;tries++) {
            int byte=io->read(100);if(byte<0) continue;
            if(r->rx_count<sizeof(r->raw)) r->raw[r->rx_count]=(uint8_t)byte;
            if(++r->rx_count>4096) {r->error=2;return;}
            enum kwst_event e=kwst_feed(stp,(uint8_t)byte);
            if(e==KWST_ERROR) {
                r->failure_length=stp->length;r->failure_at=stp->at;
                r->failure_header=stp->header[0]|((uint32_t)stp->header[1]<<8)|((uint32_t)stp->header[2]<<16)|((uint32_t)stp->header[3]<<24);
                /* Read-only diagnostic drain, never ACK or accept the error.
                 * Some vendor task packets carry firmware assertion text.
                 * Retain at most sizeof(raw) bytes; stop after1.6ms without data.
                 */
                for(unsigned tries=0,idle=0;tries<1024 && r->rx_count<sizeof(r->raw);tries++) {
                    int extra=io->read(100);
                    if(extra<0) {if(++idle==16) break;continue;}
                    idle=0;r->raw[r->rx_count++]=(uint8_t)extra;
                }
                r->error=3;return;
            }
            if(e!=KWST_DATA && e!=KWST_DUPLICATE) continue;
            n=kwst_encode(frame,sizeof(frame),0,stp->ack,0,0,0);
            if(!io->send(frame,n)) {r->error=4;return;}
            if(e==KWST_DUPLICATE || stp->task!=4 || stp->length<2 || stp->body[1]!=cmd->tx[1]) continue;
            s->length=stp->length;
            s->header=stp->header[0]|((uint32_t)stp->header[1]<<8)|((uint32_t)stp->header[2]<<16)|((uint32_t)stp->header[3]<<24);
            s->crc=stp->crc;
            volatile uint8_t *dst=s->reply;
            for(unsigned j=0;j<stp->length;j++) dst[j]=stp->body[j];
            bool valid=stp->length>=cmd->reply_len && kwmt_equal(stp->body,cmd->reply,cmd->reply_len);
#if defined(PROBE_WIFI_INIT_EXTENDED)
            if(i==5) {
                /* MT6631 returned558bytes: status/opcode plus calibration data.
                 * Match real lengths and status; do not copy the vendor's
                 * blanket opcode0x14 comparison bypass. Entire STP CRC checked.
                 */
                valid=stp->length>=6 && stp->length<=640 && stp->body[0]==2 && stp->body[1]==0x14 &&
                    ((unsigned)stp->body[2]|((unsigned)stp->body[3]<<8))+4==stp->length &&
                    stp->body[4]==0 && stp->body[5]==1;
            } else if(stp->length>64) valid=false;
#endif
            if(stp->peer_ack!=seq || !valid) {
                r->error=5;return;
            }
            s->replied=true;break;
        }
        if(!s->replied) {r->error=6;return;}
        r->completed++;seq=(seq+1)&7;
    }
    r->complete=true;
}
#endif
