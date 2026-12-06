#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "../../xnu-kernel-mtk-helio/loader/kingkong9_wifi_stp_diagnostic.h"
static int header(struct kwst_parser *p,struct kwstd_state *d,unsigned task,unsigned length,bool corrupt)
{
    uint8_t h[]={0x80,(uint8_t)((task<<4)|(length>>8)),(uint8_t)length,0};
    h[3]=(uint8_t)(h[0]+h[1]+h[2]+(corrupt?1:0));int e=0;
    for(unsigned i=0;i<4;i++) e=kwstd_feed(p,d,h[i]);return e;
}
static void init(struct kwst_parser *p,struct kwstd_state *d)
{kwst_init(p);p->expected=1;p->ack=0;p->peer_ack=0;memset(d,0,sizeof(*d));}
int main(void)
{
    struct kwst_parser p;struct kwstd_state d;init(&p,&d);
    assert(header(&p,&d,6,200,false)==KWST_MORE);
    for(unsigned i=0;i<201;i++) assert(kwstd_feed(&p,&d,(uint8_t)i)==KWST_MORE);
    assert(kwstd_feed(&p,&d,0xff)==KWSTD_LOG && d.messages==1 && !d.active);
    assert(p.expected==1 && p.ack==0 && p.peer_ack==0);
    for(unsigned i=0;i<64;i++) assert(d.text[i]==i);
    uint8_t reply[]={2,20,2,0,0,1},frame[70];unsigned n=kwst_encode(frame,70,1,6,4,reply,6);int e=0;
    for(unsigned i=0;i<n;i++) e=kwstd_feed(&p,&d,frame[i]);
    assert(e==KWST_DATA && p.expected==2 && p.ack==1 && p.peer_ack==6);
    puts("PASS INFO200 consumed without ACK/sequence mutation; following WMT CRC/sequence retained");
    init(&p,&d);assert(header(&p,&d,5,12,false)==KWST_ERROR && !d.active && !d.messages);
    init(&p,&d);assert(header(&p,&d,6,2049,false)==KWST_ERROR);
    init(&p,&d);assert(header(&p,&d,6,0,false)==KWST_ERROR);
    init(&p,&d);assert(header(&p,&d,6,80,true)==KWST_ERROR);
    puts("PASS assertion task, oversized/zero INFO and corrupted header rejected");
    init(&p,&d);assert(header(&p,&d,6,2048,false)==KWST_MORE);
    for(unsigned i=0;i<2049;i++) assert(kwstd_feed(&p,&d,0xa5)==KWST_MORE);
    assert(d.active && !d.messages);assert(kwstd_feed(&p,&d,0)==KWSTD_LOG);
    puts("PASS maximum INFO length and incomplete trailer cannot report completion");
    init(&p,&d);frame[n-1]^=1;
    for(unsigned i=0;i<n;i++) e=kwstd_feed(&p,&d,frame[i]);
    assert(e==KWST_ERROR);
    puts("PASS ordinary WMT checksum validation unchanged");
}
