#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_wmt.h"
static unsigned scenario,txcount,at,len,waited,delayed;static uint8_t rx[128];
/* Fixed captures from the vendor command tables; CRC vector is constructed
 * independently below with the published byte-table recurrence. */
static uint16_t reference_crc(const uint8_t *p,unsigned n)
{
    uint16_t table[256];
    for(unsigned i=0;i<256;i++) {unsigned r=i;for(unsigned b=0;b<8;b++) r=(r>>1)^((r&1)?0xa001:0);table[i]=(uint16_t)r;}
    uint16_t crc=0;for(unsigned i=0;i<n;i++) crc=(crc>>8)^table[(crc^p[i])&255];return crc;
}
static bool send_packet(const uint8_t *p,unsigned n)
{
    txcount++;
    if(txcount==1) {
        const uint8_t expected[]={0x80,0x40,9,0,1,4,5,0,3,0xdb,0x0e,0x68,1,0,0};
        assert(n==sizeof(expected)&&!memcmp(p,expected,n));if(scenario==1) return false;
        uint8_t response[]={0x80,0x40,6,0,2,4,2,0,0,3,0,0};
        memcpy(rx,response,sizeof(response));at=0;len=scenario==2?0:sizeof(response);
        if(scenario==3) rx[8]=1;
        return true;
    }
    if(txcount==2) {
        const uint8_t payload[]={1,4,1,0,4};
        assert(delayed==10000 && n==11 && p[0]==0x87 && p[1]==0x40 && p[2]==5 && p[3]==0xcc);
        assert(!memcmp(p+4,payload,5));assert((p[9]|(p[10]<<8))==reference_crc(payload,5));
        if(scenario==4) return false;
        uint8_t response[]={0x80,0x40,10,0xca,2,4,6,0,0,4,0xdb,0x0e,0x68,1,0,0};
        if(scenario==10) {response[0]=0x87;response[3]=0xd1;}
        if(scenario==11) {response[0]=0x88;response[3]=0xd2;}
        if(scenario==8) response[10]=0x11;
        uint16_t crc=reference_crc(response+4,10);response[14]=(uint8_t)crc;response[15]=(uint8_t)(crc>>8);
        if(scenario==6) response[3]^=1;
        if(scenario==7) response[15]^=1;
        memcpy(rx,response,sizeof(response));at=0;len=scenario==5?0:sizeof(response);
        return true;
    }
    const uint8_t ack[]={0x80,0,0,0x80};assert(n==4&&!memcmp(p,ack,4));
    return scenario!=9;
}
static int read_byte(unsigned us) {assert(us==100);waited+=us;return at<len?rx[at++]:-1;}
static void delay_us(unsigned us) {delayed+=us;}
int main(void)
{
    struct kwmt_io io={send_packet,read_byte,delay_us};
    for(scenario=0;scenario<12;scenario++) {
        txcount=at=len=waited=delayed=0;struct kwmt_result r;kwmt_negotiate(&io,&r);
        assert(r.full_verified==(scenario==0));assert(waited<=1000000 && txcount<=3);
        if(scenario==0) assert(r.stage==4 && r.acks==1 && r.rx_count==28);
        printf("WMT negotiation case %u PASS\n",scenario);
    }
    return 0;
}
