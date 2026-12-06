#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <assert.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_wlan_protocol.h"
static const uint8_t query[76]={
    [0]=0x4c,[3]=0x80,[5]=0xa0,[7]=2,[32]=0x2c,[36]=3,[37]=0xa0,[39]=0x71,
    [68]=0,[69]=0x10,[70]=2,[71]=0x80};
static const uint8_t reply[40]={
    0x24,0,0,0xe0, 0,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,0,
    0x10,0,0,0xe0, 2,0x71,0,0, 0,0x10,2,0x80, 0,0x8a,0,0,
    0xa5,0xa5,0xa5,0xa5};
int main(void)
{
    uint8_t out[80],bad[40];uint32_t value;
    memset(out,0xcc,sizeof(out));
    assert(kwr_query(out,sizeof(out),0x71,KWR_HVR)==76);
    assert(!memcmp(out,query,76));for(unsigned i=76;i<80;i++) assert(out[i]==0xcc);
    assert(kwr_query(out,76,0,KWR_FVR)==76 && out[68]==4 && out[39]==0);
    puts("PASS register query bytes, sequence zero, output guards");
    for(unsigned n=0;n<76;n++) {memset(out,0xcc,sizeof(out));assert(!kwr_query(out,n,1,KWR_HVR));for(unsigned i=0;i<80;i++) assert(out[i]==0xcc);}
    assert(!kwr_query(out,80,1,0x80021008));assert(!kwr_query(0,80,1,KWR_HVR));
    puts("PASS short output and register-write/non-whitelist rejection");
    value=0;assert(kwr_reply(reply,36,0x71,KWR_HVR,&value)==KWR_EVENT_OK && value==0x8a00);
    assert(kwr_reply(reply,40,0x71,KWR_HVR,&value)==KWR_EVENT_OK);
    for(unsigned n=0;n<36;n++) {value=0xfeed;assert(kwr_reply(reply,n,0x71,KWR_HVR,&value)==KWR_EVENT_SHORT && value==0xfeed);}
    puts("PASS 20-byte RXD, alignment padding and every truncation");
    for(unsigned i=0;i<4;i++) {
        memcpy(bad,reply,40);bad[i<2?0:20]=(uint8_t[]){35,41,15,17}[i];value=0xfeed;
        assert(kwr_reply(bad,40,0x71,KWR_HVR,&value)==KWR_EVENT_LENGTH && value==0xfeed);
    }
    puts("PASS inconsistent outer/event lengths");
    const unsigned offsets[]={3,23,24,25,28};
    const enum kwr_event_status errors[]={KWR_EVENT_TYPE,KWR_EVENT_TYPE,KWR_EVENT_ID,KWR_EVENT_SEQUENCE,KWR_EVENT_ADDRESS};
    for(unsigned i=0;i<5;i++) {memcpy(bad,reply,40);bad[offsets[i]]^=i==0?0x20:1;value=0xfeed;
        assert(kwr_reply(bad,40,0x71,KWR_HVR,&value)==errors[i] && value==0xfeed);}
    puts("PASS packet type, event ID, stale sequence and wrong register");
    memset(bad,0,sizeof(bad));memcpy(bad,reply,16);memcpy(bad+16,reply+20,16);
    assert(kwr_reply(bad,40,0x71,KWR_HVR,&value)!=KWR_EVENT_OK);
    puts("PASS old 16-byte RXD rejected");
}
