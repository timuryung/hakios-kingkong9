#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_capability_protocol.h"
static void put16(uint8_t *p,unsigned v) {p[0]=(uint8_t)v;p[1]=(uint8_t)(v>>8);}
static void put32(uint8_t *p,uint32_t v) {for(unsigned i=0;i<4;i++)p[i]=(uint8_t)(v>>(8*i));}
static unsigned fixture(uint8_t *p)
{
    memset(p,0,3840); unsigned at=36;
    const unsigned tag[]={5,6,8,0x12345678},size[]={20,24,12,3};
    p[24]=0xec;p[25]=15;put16(p+2,0xe000);put16(p+22,0xe000);put16(p+32,4);
    for(unsigned i=0;i<4;i++) {
        put32(p+at,tag[i]);put32(p+at+4,size[i]);at+=8;
        for(unsigned n=0;n<size[i];n++)p[at+n]=(uint8_t)(i+n);
        at+=size[i];
    }
    put16(p,at);put16(p+20,at-20);return at;
}
int main(void)
{
    uint8_t cmd[65],saved[65],p[3840],original[3840];
    memset(cmd,0xa5,sizeof(cmd));memcpy(saved,cmd,sizeof(cmd));
    assert(!kwcp_query(cmd,63,1) && !kwcp_query(cmd,65,0) && !kwcp_query(0,65,1));
    assert(!memcmp(cmd,saved,sizeof(cmd)));
    for(unsigned s=1;s<256;s++) {
        assert(kwcp_query(cmd,64,(uint8_t)s)==64 && cmd[64]==0xa5);
        uint8_t expected[64]={64,0,0,0x80,0,0xa0,0,2};
        expected[32]=32;expected[36]=0x8a;expected[37]=0xa0;expected[39]=(uint8_t)s;expected[42]=3;
        assert(!memcmp(cmd,expected,64));
    }
    puts("PASS exact TX15 query, sequence range and output guards");
    unsigned length=fixture(p); memcpy(original,p,sizeof(p));
    struct kwcp_capability result={0},sentinel;
    assert(kwcp_parse(p,length,15,&result));
    assert(result.elements==4 && result.product==0x100 && result.software==0x201 && result.build==0x403);
    assert(result.ht==2 && result.vht==3 && result.band5==4);
    memset(&sentinel,0xa5,sizeof(sentinel));result=sentinel;
    for(unsigned n=0;n<length;n++) {
        assert(!kwcp_parse(p,n,15,&result)); assert(!memcmp(&result,&sentinel,sizeof(result)));
    }
    assert(!kwcp_parse(p,3841,15,&result) && !kwcp_parse(p,length,14,&result));
    puts("PASS capability TLVs, unknown tag, truncation and stale sequence");
    const unsigned offsets[]={2,22,24,25};
    for(unsigned i=0;i<sizeof(offsets)/sizeof(*offsets);i++) {
        memcpy(p,original,sizeof(p));p[offsets[i]]^=1;assert(!kwcp_parse(p,length,15,&result));
    }
    for(unsigned n=0;n<length-20;n++) {
        memcpy(p,original,sizeof(p));put16(p+20,n);assert(!kwcp_parse(p,length,15,&result));
    }
    memcpy(p,original,sizeof(p));put16(p+20,length-19);assert(!kwcp_parse(p,length,15,&result));
    memcpy(p,original,sizeof(p));put16(p,length+1);assert(!kwcp_parse(p,length,15,&result));
    puts("PASS nested event lengths, packet types and event identifier");
    const unsigned starts[]={36,64,96,116};
    for(unsigned i=0;i<4;i++) {
        memcpy(p,original,sizeof(p));put32(p+starts[i]+4,0xffffffff);assert(!kwcp_parse(p,length,15,&result));
    }
    for(unsigned count=0;count<10;count++) {
        if(count==4)continue;
        memcpy(p,original,sizeof(p));put16(p+32,count);assert(!kwcp_parse(p,length,15,&result));
    }
    memcpy(p,original,sizeof(p));put32(p+116,5);put32(p+120,3);assert(!kwcp_parse(p,length,15,&result));
    memcpy(p,original,sizeof(p));put32(p+36,0x55);assert(!kwcp_parse(p,length,15,&result));
    assert(!memcmp(&result,&sentinel,sizeof(result)));
    puts("PASS TLV overflow, count mismatch, duplicate and missing required elements");
}
