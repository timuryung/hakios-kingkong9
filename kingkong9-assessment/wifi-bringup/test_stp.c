#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_stp.h"
static enum kwst_event feed(struct kwst_parser *p,const uint8_t *data,unsigned n)
{enum kwst_event e=KWST_MORE;for(unsigned i=0;i<n;i++) e=kwst_feed(p,data[i]);return e;}
int main(void)
{
    struct kwst_parser p;uint8_t f[70],reply[]={2,4,6,0,0,4,0xdb,0x0e,0x68,1};
    assert(kwst_crc((const uint8_t *)"123456789",9)==0xbb3d);
    kwst_init(&p);unsigned n=kwst_encode(f,sizeof(f),0,7,4,reply,sizeof(reply));assert(n==16);
    assert(f[0]==0x87 && f[1]==0x40 && f[2]==10 && f[3]==0xd1);
    assert(feed(&p,f,n)==KWST_DATA && p.ack==0 && p.expected==1 && p.task==4 && !memcmp(p.body,reply,10));
    assert(feed(&p,f,n)==KWST_DUPLICATE && p.expected==1);
    for(unsigned i=1;i<17;i++) {
        n=kwst_encode(f,sizeof(f),i&7,0,4,reply,10);
        assert(feed(&p,f,n)==KWST_DATA && p.expected==((i+1)&7));
    }
    puts("sequence and wraparound PASS");
    n=kwst_encode(f,sizeof(f),4,0,4,reply,10);assert(feed(&p,f,n)==KWST_ERROR && p.expected==1);
    kwst_init(&p);n=kwst_encode(f,sizeof(f),0,7,4,reply,10);f[n-1]^=1;
    assert(feed(&p,f,n)==KWST_ERROR && p.expected==0 && p.ack==7);
    f[n-1]^=1;f[3]^=1;assert(feed(&p,f,4)==KWST_ERROR && p.expected==0);
    f[3]^=1;assert(feed(&p,f,n)==KWST_DATA);
    puts("corruption and out-of-order rejection PASS");
    n=kwst_encode(f,sizeof(f),0,3,0,NULL,0);assert(n==4 && f[3]==0x83);
    assert(feed(&p,f,n)==KWST_ACK && p.peer_ack==3 && p.expected==1);
    for(unsigned cut=0;cut<16;cut++) {
        kwst_init(&p);n=kwst_encode(f,sizeof(f),0,7,4,reply,10);
        assert(feed(&p,f,cut)==KWST_MORE && p.expected==0);
    }
    puts("ACK and truncated frames PASS");
    kwst_init(&p);uint8_t big[]={0x80,0x40,65,1};assert(feed(&p,big,4)==KWST_ERROR);
    assert(!kwst_encode(f,5,0,7,4,reply,10));assert(!kwst_encode(f,70,8,7,4,reply,10));
    assert(!kwst_encode(f,70,0,7,4,NULL,10));
    for(unsigned i=0;i<1000;i++) assert(kwst_feed(&p,0x55)==KWST_MORE);
    n=kwst_encode(f,sizeof(f),0,7,4,reply,10);assert(feed(&p,f,n)==KWST_DATA);
    puts("bounds and synchronization PASS");return 0;
}
